#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]
use std::os::windows::process::CommandExt;
use std::{
    env,
    fs::{self, OpenOptions},
    io::{Read, Write},
    net::{SocketAddr, TcpListener, TcpStream},
    path::PathBuf,
    process::{Child, Command, Stdio},
    sync::{
        atomic::{AtomicBool, Ordering},
        Arc, Mutex,
    },
    thread,
    time::{Duration, Instant},
};
use tauri::{Emitter, Manager, State, WebviewUrl, WebviewWindowBuilder};
mod book_drop;
mod window_palette;
mod platforms;

const DEFAULT_PORT: u16 = 18772;
mod local_files;
fn default_data_root() -> PathBuf {
    if let Some(configured) = env::var_os("INKDESK_DATA").filter(|v| !v.is_empty()) {
        return PathBuf::from(configured);
    }
    if let Some(local) = env::var_os("LOCALAPPDATA").filter(|v| !v.is_empty()) {
        return PathBuf::from(local).join("InkDesk");
    }
    if let Some(profile) = env::var_os("USERPROFILE").filter(|v| !v.is_empty()) {
        return PathBuf::from(profile).join("InkDesk");
    }
    env::current_exe()
        .ok()
        .and_then(|p| p.parent().map(|d| d.join("data")))
        .unwrap_or_else(|| PathBuf::from("InkDeskData"))
}
fn model_root(data_root: &std::path::Path) -> PathBuf {
    for key in ["INKDESK_OLLAMA_MODELS", "OLLAMA_MODELS"] {
        if let Some(val) = env::var_os(key).filter(|v| !v.is_empty()) {
            return PathBuf::from(val);
        }
    }
    let managed = data_root.join("models").join("ollama");
    if managed.is_dir() {
        return managed;
    }
    if let Some(profile) = env::var_os("USERPROFILE").filter(|v| !v.is_empty()) {
        let user_ollama = PathBuf::from(profile).join(".ollama").join("models");
        if user_ollama.is_dir() {
            return user_ollama;
        }
    }
    managed
}
fn model_runtime_dir(data_root: &std::path::Path) -> PathBuf {
    if let Some(val) = env::var_os("INKDESK_OLLAMA_BIN").filter(|v| !v.is_empty()) {
        let path = PathBuf::from(val);
        return if path.is_file() {
            path.parent().map(PathBuf::from).unwrap_or(path)
        } else {
            path
        };
    }
    data_root.join("runtime").join("ollama")
}
fn drive_label(path: &std::path::Path) -> String {
    use std::path::{Component, Prefix};
    match path.components().next() {
        Some(Component::Prefix(prefix)) => match prefix.kind() {
            Prefix::Disk(letter) | Prefix::VerbatimDisk(letter) => {
                format!("{} 盘", (letter as char).to_ascii_uppercase())
            }
            _ => "本机目录".into(),
        },
        _ => "本机目录".into(),
    }
}
fn pick_port() -> Result<u16, String> {
    let preferred = env::var("INKDESK_PORT")
        .ok()
        .and_then(|s| s.parse::<u16>().ok())
        .unwrap_or(DEFAULT_PORT);
    for candidate in std::iter::once(preferred).chain(DEFAULT_PORT..=DEFAULT_PORT + 100) {
        if let Ok(listener) = TcpListener::bind(("127.0.0.1", candidate)) {
            let port = listener.local_addr().map(|a| a.port()).unwrap_or(candidate);
            drop(listener);
            return Ok(port);
        }
    }
    let listener =
        TcpListener::bind(("127.0.0.1", 0)).map_err(|e| format!("无法分配本机空闲端口：{e}"))?;
    let port = listener.local_addr().map_err(|e| e.to_string())?.port();
    drop(listener);
    Ok(port)
}
#[derive(Clone)]
struct Control {
    child: Arc<Mutex<Option<Child>>>,
    ready: Arc<AtomicBool>,
    root: PathBuf,
    port: u16,
}
impl Control {
    fn child_running(&self) -> bool {
        self.child
            .lock()
            .ok()
            .and_then(|mut c| c.as_mut().map(|p| matches!(p.try_wait(), Ok(None))))
            .unwrap_or(false)
    }
}
fn request(port: u16, path: &str) -> Option<String> {
    let addr: SocketAddr = format!("127.0.0.1:{port}").parse().ok()?;
    let mut stream = TcpStream::connect_timeout(&addr, Duration::from_millis(300)).ok()?;
    stream.set_read_timeout(Some(Duration::from_secs(2))).ok()?;
    stream
        .write_all(
            format!("GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n\r\n")
                .as_bytes(),
        )
        .ok()?;
    let mut output = String::new();
    stream.take(16384).read_to_string(&mut output).ok()?;
    Some(output)
}
fn matches_backend(response: &str, expected: u32) -> bool {
    let Some((header, body)) = response.split_once("\r\n\r\n") else { return false };
    if header.split_whitespace().nth(1) != Some("200") {
        return false;
    }
    let Ok(value) = serde_json::from_str::<serde_json::Value>(body) else { return false };
    value["app"] == "InkDesk" && value["pid"] == expected && value["version"] == env!("CARGO_PKG_VERSION")
}

#[test]
fn readiness_requires_the_launched_process_and_version() {
    let correct = format!("HTTP/1.1 200 OK\r\n\r\n{}", serde_json::json!({
        "app":"InkDesk","pid":123,"version":env!("CARGO_PKG_VERSION")
    }));
    assert!(matches_backend(&correct, 123));
    assert!(!matches_backend(&correct, 321));
    assert!(!matches_backend(&correct.replace("200 OK", "503 Unavailable"), 123));
    assert!(!matches_backend(&correct.replace(env!("CARGO_PKG_VERSION"), "0.0.0"), 123));
    assert!(!matches_backend("HTTP/1.1 200 OK\r\n\r\n{", 123));
}

fn set_message(window: &tauri::WebviewWindow, message: &str, error: bool) {
    let text = serde_json::to_string(message).unwrap_or_default();
    let state = if error { "error" } else { "waiting" };
    let _=window.eval(&format!("(()=>{{const update=()=>{{document.documentElement.dataset.startupState='{state}';const message=document.getElementById('message');if(message)message.textContent={text};window.dispatchEvent(new CustomEvent('inkdesk:startup-state',{{detail:{{state:'{state}',message:{text}}}}}));}};if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',update,{{once:true}});else update();}})();"));
}

#[tauri::command]
async fn pick_file(kind: String) -> Result<Option<String>, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let dialog = rfd::FileDialog::new().set_title("选择本地文件");
        let dialog = match kind.as_str() {
            "course" => dialog.add_filter("课程包", &["learncourse", "zip"]),
            "migration" => dialog.add_filter("迁移包", &["deskpack"]),
            "json" => dialog.add_filter("进度 JSON", &["json"]),
            "zip" => dialog.add_filter("完整备份 ZIP", &["zip"]),
            "import" => dialog.add_filter("本地文件", &["pdf", "json", "zip"]),
            _ => return Err("文件类型无效".to_string()),
        };
        Ok(dialog.pick_file().map(|p| p.to_string_lossy().to_string()))
    })
    .await
    .map_err(|e| e.to_string())?
}
#[tauri::command]
fn open_data(control: State<Control>) -> Result<(), String> {
    Command::new("explorer.exe")
        .arg(&control.root)
        .spawn()
        .map(|_| ())
        .map_err(|e| e.to_string())
}

fn storage_location(kind: &str, control: &Control) -> Result<PathBuf, String> {
    match kind {
        "models" => Ok(model_root(&control.root)),
        "runtime" => Ok(model_runtime_dir(&control.root)),
        "data" => Ok(control.root.clone()),
        "program" => env::current_exe()
            .ok()
            .and_then(|path| path.parent().map(PathBuf::from))
            .ok_or("程序目录不可用".into()),
        "cache" => Ok(control.root.join("runtime")),
        "logs" => Ok(control.root.join("logs")),
        "backups" => Ok(control.root.join("backups")),
        _ => Err("存储位置无效".into()),
    }
}

#[tauri::command]
async fn storage_info(control: State<'_, Control>) -> Result<serde_json::Value, String> {
    let state = control.inner().clone();
    tauri::async_runtime::spawn_blocking(move || {
        let mut locations=Vec::new();
        for (kind,label) in [("models","模型权重"),("runtime","托管运行时"),("data","当前数据"),("program","当前程序"),("cache","缓存与临时文件"),("backups","本机备份")] {
            let path=storage_location(kind,&state)?;
            locations.push(serde_json::json!({"id":kind,"label":label,"path":path.to_string_lossy(),"exists":path.is_dir()}));
        }
        let mut models=Vec::new();
        let ollama_models=model_root(&state.root);
        let library=ollama_models.join("manifests/registry.ollama.ai/library");
        if library.is_dir(){
            for model in fs::read_dir(&library).map_err(|_|"无法读取本机模型目录")? {
                let model=model.map_err(|_|"无法读取模型清单")?;
                if !model.file_type().map_err(|_|"无法读取模型清单")?.is_dir(){continue}
                for tag in fs::read_dir(model.path()).map_err(|_|"无法读取模型版本")? {
                    let tag=tag.map_err(|_|"无法读取模型版本")?;
                    if tag.file_type().map_err(|_|"无法读取模型版本")?.is_file(){
                        models.push(format!("{}:{}",model.file_name().to_string_lossy(),tag.file_name().to_string_lossy()));
                    }
                }
            }
        }
        models.sort();
        let runtime_dir=model_runtime_dir(&state.root);
        Ok(serde_json::json!({"locations":locations,"models":models,"drive_label":drive_label(&state.root),"drive_available":state.root.is_dir(),"runtime_available":runtime_dir.join("ollama.exe").is_file(),"acceptance":state.root.file_name().is_some_and(|name|name.to_string_lossy().contains("Acceptance")),"port":state.port}))
    }).await.map_err(|error|error.to_string())?
}

#[tauri::command]
fn open_storage_location(kind: String, control: State<Control>) -> Result<(), String> {
    let path = storage_location(&kind, &control)?;
    if !path.is_dir() {
        return Err("该目录尚不存在，请先完成对应部署；未自动建立其他数据目录".into());
    }
    Command::new("explorer.exe")
        .arg(path)
        .spawn()
        .map(|_| ())
        .map_err(|error| error.to_string())
}

#[tauri::command]
async fn pick_comics(window: tauri::WebviewWindow, folder: bool) -> Result<Vec<String>, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let dialog = rfd::FileDialog::new().set_parent(&window);
        let paths = if folder {
            dialog
                .set_title("选择漫画文件夹")
                .pick_folder()
                .into_iter()
                .collect()
        } else {
            dialog
                .set_title("选择漫画文件")
                .add_filter(
                    "漫画",
                    &[
                        "zip", "cbz", "rar", "cbr", "7z", "cb7", "pdf", "jpg", "jpeg", "png",
                        "webp", "gif", "bmp",
                    ],
                )
                .pick_files()
                .unwrap_or_default()
        };
        if paths.len() > 100 {
            return Err("每次最多选择 100 个文件，请分批添加".to_string());
        }
        Ok(paths
            .into_iter()
            .map(|path| path.to_string_lossy().to_string())
            .collect())
    })
    .await
    .map_err(|e| e.to_string())?
}

#[tauri::command]
async fn pick_book_files() -> Result<Vec<String>, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let files = rfd::FileDialog::new()
            .set_title("选择本地书籍")
            .add_filter("书籍", &["txt", "epub", "pdf"])
            .pick_files()
            .unwrap_or_default();
        if files.len() > 100 {
            return Err("每次最多选择 100 本书，请分批添加".to_string());
        }
        Ok(files
            .into_iter()
            .map(|path| path.to_string_lossy().to_string())
            .collect())
    })
    .await
    .map_err(|e| e.to_string())?
}

#[tauri::command]
async fn pick_book_folder(window: tauri::WebviewWindow) -> Result<Option<String>, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let Some(path) = rfd::FileDialog::new()
            .set_parent(&window)
            .set_title("选择书籍文件夹")
            .pick_folder()
        else {
            return Ok(None);
        };
        if !path.is_dir() {
            return Err("请选择有效的书籍文件夹".to_string());
        }
        Ok(Some(path.to_string_lossy().to_string()))
    })
    .await
    .map_err(|e| e.to_string())?
}

#[tauri::command]
async fn pick_book_cover(window: tauri::WebviewWindow) -> Result<Option<String>, String> {
    tauri::async_runtime::spawn_blocking(move || {
        Ok(rfd::FileDialog::new()
            .set_parent(&window)
            .set_title("选择图书封面")
            .add_filter("封面图片", &["png", "jpg", "jpeg", "webp"])
            .pick_file()
            .map(|path| path.to_string_lossy().to_string()))
    })
    .await
    .map_err(|e| e.to_string())?
}

#[tauri::command]
async fn pick_font_file() -> Result<Option<String>, String> {
    tauri::async_runtime::spawn_blocking(move || {
        Ok(rfd::FileDialog::new()
            .set_title("选择本地字体")
            .add_filter("字体", &["ttf", "otf", "woff", "woff2"])
            .pick_file()
            .map(|path| path.to_string_lossy().to_string()))
    })
    .await
    .map_err(|e| e.to_string())?
}

#[tauri::command]
async fn list_system_fonts() -> Result<Vec<(String, String)>, String> {
    use windows::core::{w, BOOL, PCWSTR};
    use windows::Win32::Graphics::DirectWrite::{
        DWriteCreateFactory, IDWriteFactory, IDWriteLocalizedStrings, DWRITE_FACTORY_TYPE_SHARED,
    };

    fn localized_name(
        names: &IDWriteLocalizedStrings,
        locale: PCWSTR,
        fallback: u32,
    ) -> windows::core::Result<(String, u32)> {
        // DirectWrite 返回的 UTF-16 长度不含末尾空字符。
        unsafe {
            let mut index = 0;
            let mut found = BOOL::default();
            names.FindLocaleName(locale, &mut index, &mut found)?;
            if !found.as_bool() {
                index = fallback;
            }
            let length = names.GetStringLength(index)? as usize;
            let mut buffer = vec![0u16; length + 1];
            names.GetString(index, &mut buffer)?;
            Ok((String::from_utf16_lossy(&buffer[..length]), index))
        }
    }

    tauri::async_runtime::spawn_blocking(|| -> windows::core::Result<Vec<(String, String)>> {
        unsafe {
            let factory: IDWriteFactory = DWriteCreateFactory(DWRITE_FACTORY_TYPE_SHARED)?;
            let mut collection = None;
            factory.GetSystemFontCollection(&mut collection, true)?;
            let collection = collection.ok_or_else(windows::core::Error::empty)?;
            let mut result = Vec::with_capacity(collection.GetFontFamilyCount() as usize);
            for i in 0..collection.GetFontFamilyCount() {
                let names = collection.GetFontFamily(i)?.GetFamilyNames()?;
                let (name, index) = localized_name(&names, w!("en-us"), 0)?;
                let (display, _) = localized_name(&names, w!("zh-cn"), index)?;
                result.push((name, display));
            }
            Ok(result)
        }
    })
    .await
    .map_err(|_| "无法完成系统字体读取，请重试。".to_string())?
    .map_err(|e| format!("Windows 系统字体读取失败（{}）。", e.code()))
}

#[tauri::command]
fn open_web_link(url: String) -> Result<(), String> {
    let parsed = tauri::Url::parse(&url).map_err(|_| "网页链接格式不正确".to_string())?;
    if !matches!(parsed.scheme(), "http" | "https") || parsed.host_str().is_none() {
        return Err("只支持打开 HTTP 或 HTTPS 网页链接".to_string());
    }
    Command::new("explorer.exe")
        .arg(parsed.as_str())
        .spawn()
        .map(|_| ())
        .map_err(|e| format!("无法打开网页：{e}"))
}

// 用户选择导出位置；独占创建文件，重复导出另存编号，不覆盖已有笔记。
#[tauri::command]
async fn save_excerpt_image(png: Vec<u8>, filename: Option<String>) -> Result<bool, String> {
    if png.len() > 12 * 1024 * 1024 || !png.starts_with(b"\x89PNG\r\n\x1a\n") {
        return Err("摘录卡片不是有效的 PNG 图片或尺寸过大".to_string());
    }
    tauri::async_runtime::spawn_blocking(move || {
        // 仅作为文件名建议，实际位置仍由用户在原生对话框内选择。
        let label: String = filename
            .unwrap_or_default()
            .chars()
            .filter(|c| !c.is_control() && !"<>:\"/\\|?*".contains(*c))
            .take(88)
            .collect();
        let label = label.trim_matches(|c: char| c.is_whitespace() || c == '.');
        let suggested = if label.is_empty() {
            "光猫阅读-摘录卡.png".to_string()
        } else {
            format!("光猫阅读-{label}.png")
        };
        let Some(mut path) = rfd::FileDialog::new()
            .set_title("保存摘录卡片")
            .add_filter("PNG 图片", &["png"])
            .set_file_name(&suggested)
            .save_file() else {
                return Ok(false);
            };
        path.set_extension("png");
        local_files::publish_export(&path, |file| {
            file.write_all(&png)?;
            file.sync_all()
        }).map(|_| true)
    })
    .await
    .map_err(|e| e.to_string())?
}

#[tauri::command]
async fn save_markdown_export(
    filename: String,
    body: String,
    format: Option<String>,
) -> Result<Option<String>, String> {
    let extension = match format.as_deref().unwrap_or("md") {
        "md" => "md",
        "txt" => "txt",
        "json" => "json",
        _ => return Err("只支持 Markdown、TXT 或 JSON 导出".to_string()),
    };
    if body.len() > 64 * 1024 * 1024 {
        return Err("内容过大，请按章节导出".to_string());
    }
    tauri::async_runtime::spawn_blocking(move || {
        let safe_name: String = filename
            .chars()
            .filter(|c| !c.is_control() && !"<>:\"/\\|?*".contains(*c))
            .take(120)
            .collect();
        let suggested = if safe_name.trim().is_empty() {
            format!("导出内容.{extension}")
        } else {
            safe_name
        };
        let label = if extension == "txt" {
            "TXT 文本"
        } else if extension == "json" {
            "JSON 规则"
        } else {
            "Markdown 文档"
        };
        let selected = rfd::FileDialog::new()
            .set_title("导出内容，选择保存位置")
            .add_filter(label, &[extension])
            .set_file_name(&suggested)
            .save_file();
        let Some(mut path) = selected else {
            return Ok(None);
        };
        path.set_extension(extension);
        local_files::publish_export(&path, |file| {
            file.write_all(body.as_bytes())?;
            file.sync_all()
        }).map(|saved| Some(saved.to_string_lossy().into_owned()))
    })
    .await
    .map_err(|e| e.to_string())?
}

#[tauri::command]
fn set_window_palette(window: tauri::WebviewWindow, control: State<Control>, rgb: [u8; 3], night: bool) {
    window_palette::apply(&window, rgb);
    let _ = window_palette::remember_night(&control.root, night);
}

#[tauri::command]
fn mark_ready(control: State<Control>) {
    control.ready.store(true, Ordering::SeqCst);
}

#[tauri::command]
async fn finish_exit(app: tauri::AppHandle, control: State<'_, Control>) -> Result<(), String> {
    let state = control.inner().clone();
    tauri::async_runtime::spawn_blocking(move || {
        // 正在读取原站大图时，服务可能要等当前请求结束后才能安全退出。
        let deadline = Instant::now() + Duration::from_secs(60);
        while state.child_running() {
            if Instant::now() > deadline {
                return Err("后台仍在退出，请稍后再试".to_string());
            }
            thread::sleep(Duration::from_millis(150));
        }
        app.exit(0);
        Ok(())
    })
    .await
    .map_err(|e| e.to_string())?
}

// 首次打开和扉页的「重新尝试」共用这条路径。只有上次服务已经退出才允许再起一个。
fn launch_or_reuse(control: &Control) -> Result<u32, String> {
    let mut slot = control.child.lock().map_err(|_| "启动状态不可用，请关闭后重新打开。")?;
    if let Some(child) = slot.as_mut() {
        if child.try_wait().map_err(|_| "无法核对后台状态，请关闭窗口后再试。")?.is_none() {
            return Ok(child.id());
        }
    }
    let exe = env::current_exe().map_err(|_| "无法定位程序目录，请使用完整程序包。")?;
    let backend = exe.parent().ok_or("程序目录无效")?.join("backend").join("glowcatreader-server.exe");
    if !backend.is_file() {
        return Err("缺少光猫阅读后台程序。尚未打开书库，原有记录未改动。请补全程序文件后重试。".into());
    }
    let logs = control.root.join("logs");
    let log_error = "尚未打开书库。无法写入日志，请检查数据目录权限与磁盘空间后重试。";
    fs::create_dir_all(&logs).map_err(|_| log_error)?;
    let log = OpenOptions::new().create(true).append(true).open(logs.join("server-console.log"))
        .map_err(|_| log_error)?;
    let child = Command::new(backend)
        .arg("--data").arg(&control.root)
        .arg("--port").arg(control.port.to_string())
        .arg("--parent").arg(std::process::id().to_string())
        .creation_flags(0x08000000)
        .stdout(Stdio::from(log.try_clone().map_err(|_| log_error)?))
        .stderr(Stdio::from(log))
        .spawn().map_err(|_| "尚未打开书库。本地服务未能启动，请检查程序完整性及执行权限后重试。")?;
    let id = child.id();
    *slot = Some(child);
    Ok(id)
}

fn open_workspace(window: &tauri::WebviewWindow, control: &Control) -> Result<(), String> {
    let expected = launch_or_reuse(control)?;
    // 旧库升级会先备份，等待期间继续核对同一进程，避免重复启动或连接其他服务。
    let startup = Instant::now();
    let mut notified = 0;
    let url = format!("http://127.0.0.1:{}/?v={}", control.port, env!("CARGO_PKG_VERSION"));
    loop {
        if !control.child_running() {
            return Err("本地服务已退出，未能核实书库状态。请保留原目录，查看日志中的 server-console.log 后重试。".into());
        }
        let response = request(control.port, "/api/health");
        if response.as_ref().is_some_and(|text| matches_backend(text, expected)) {
            window.navigate(url.parse().map_err(|_| "工作台地址无效")?)
                .map_err(|_| "本地服务已就绪，工作台未能打开。请重试。")?;
            return Ok(());
        }
        let elapsed = startup.elapsed().as_secs();
        if elapsed >= 40 && elapsed >= notified + 5 {
            let detail = if response.is_some() {
                "已收到响应，但服务身份或版本不匹配。请检查程序文件是否完整。"
            } else {
                "正在等待本地服务，首次准备或升级书库可能较慢。"
            };
            set_message(window, &format!("{detail} 已等待 {elapsed} 秒，仍在自动检查。"), false);
            notified = elapsed;
        }
        thread::sleep(Duration::from_millis(250));
    }
}

fn main() {
    if let Err(message) = local_files::load_portable_env() {
        rfd::MessageDialog::new()
            .set_title("光猫阅读 · 已暂停打开书库")
            .set_description(message)
            .set_level(rfd::MessageLevel::Error)
            .show();
        return;
    }
    let root = default_data_root();
    if !root.is_absolute() {
        rfd::MessageDialog::new()
            .set_title("光猫阅读 · 数据位置无效")
            .set_description("数据目录必须为有效的绝对路径，请检查 INKDESK_DATA 配置。")
            .set_level(rfd::MessageLevel::Error)
            .show();
        return;
    }
    let temporary = root.join("runtime").join("temp");
    if let Err(error) = fs::create_dir_all(&temporary) {
        rfd::MessageDialog::new()
            .set_title("光猫阅读 · 无法写入数据目录")
            .set_description(format!("请检查数据目录权限与磁盘空间：{error}"))
            .set_level(rfd::MessageLevel::Error)
            .show();
        return;
    }
    let port = match pick_port() {
        Ok(p) => p,
        Err(error) => {
            rfd::MessageDialog::new()
                .set_title("光猫阅读 · 端口初始化失败")
                .set_description(error)
                .set_level(rfd::MessageLevel::Error)
                .show();
            return;
        }
    };
    env::set_var("TEMP", &temporary);
    env::set_var("TMP", &temporary);
    env::set_var("TMPDIR", &temporary);
    env::set_var(
        "WEBVIEW2_USER_DATA_FOLDER",
        root.join("runtime").join("webview"),
    );
    let control = Control {
        child: Arc::new(Mutex::new(None)),
        ready: Arc::new(AtomicBool::new(false)),
        root,
        port,
    };
    let setup_control = control.clone();
    let app=tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app,_,_|{if let Some(w)=app.get_webview_window("main"){let _=w.unminimize();let _=w.show();let _=w.set_focus();}}))
        .manage(control.clone())
        .invoke_handler(tauri::generate_handler![pick_file,pick_book_files,pick_book_folder,pick_book_cover,pick_font_file,list_system_fonts,open_web_link,platforms::platform_tab,open_data,storage_info,open_storage_location,save_markdown_export,save_excerpt_image,finish_exit,mark_ready,set_window_palette,pick_comics])
        .setup(move |app|{
            let control=setup_control.clone();
            app.add_capability(include_str!("startup-capability.json"))?;
            app.add_capability(include_str!("main-capability.json").replace("APPPORT",&control.port.to_string()))?;
            let monitor=app.primary_monitor()?;
            // 按工作区和 DPI 限制初始客户区，给标题栏、边框及任务栏留出空间。
            let (width,height)=monitor.as_ref().map(|m|{
                let area=m.work_area();let scale=m.scale_factor();
                (1440_f64.min((area.size.width as f64/scale-48.).max(1.)),900_f64.min((area.size.height as f64/scale-72.).max(1.)))
            }).unwrap_or((1360.,840.));
            let allowed_port=control.port;
            let starting=Arc::new(AtomicBool::new(false));
            let night=window_palette::starts_at_night(&control.root);
            let background=if night { tauri::webview::Color(17,34,36,255) }
                else { tauri::webview::Color(246,243,234,255) };
            let window=WebviewWindowBuilder::new(app,"main",WebviewUrl::App("index.html".into()))
                .title("光猫阅读").decorations(true).visible(false)
                .initialization_script(if night { window_palette::NIGHT_START } else { "" })
                .background_color(background).inner_size(width,height).min_inner_size(830_f64.min(width),580_f64.min(height))
                // 书架和设置页共用 HTML5 拖放。外部文件路径由 WebView2 的文件对象提供。
                .disable_drag_drop_handler()
                .data_directory(control.root.join("runtime").join("webview"))
                .on_navigation(move |url|(url.scheme()=="tauri"&&url.host_str()==Some("localhost"))||(url.scheme()=="http"&&url.host_str()==Some("tauri.localhost"))||(url.scheme()=="http"&&url.host_str()==Some("127.0.0.1")&&url.port()==Some(allowed_port)))
                .on_page_load(move |window,payload|{
                    // 新文档替换旧页面后，等待它注册关闭监听并调用 mark_ready。
                    if matches!(payload.event(),tauri::webview::PageLoadEvent::Started){
                        window.state::<Control>().ready.store(false,Ordering::SeqCst);
                        platforms::close_all();
                        return;
                    }
                    // 等本地扉页就绪再启动，避免错误通知发给即将消失的空文档。
                    let url=payload.url();
                    let splash=matches!((url.scheme(),url.host_str()),
                        ("tauri",Some("localhost"))|("http",Some("tauri.localhost")));
                    if !splash || starting.swap(true,Ordering::SeqCst){return}
                    let pending=starting.clone();
                    let state=window.state::<Control>().inner().clone();
                    thread::spawn(move || {
                        let result=open_workspace(&window,&state);
                        pending.store(false,Ordering::SeqCst);
                        if let Err(error)=result{set_message(&window,&error,true)}
                    });
                })
                .build()?;
            // 在书库偏好可用前，启动画面和原生标题栏使用同一组日夜纸色。
            let paper=if night||matches!(window.theme(),Ok(tauri::Theme::Dark)){[17,34,36]}else{[246,243,234]};
            window.set_background_color(Some(tauri::webview::Color(paper[0],paper[1],paper[2],255)))?;
            window_palette::apply(&window, paper);
            book_drop::attach(&window,allowed_port);
            if let Some(m)=monitor {
                let area=m.work_area();let outer=window.outer_size()?;
                window.set_position(tauri::PhysicalPosition::new(area.position.x+(area.size.width.saturating_sub(outer.width)/2) as i32,area.position.y+(area.size.height.saturating_sub(outer.height)/2) as i32))?;
            }else{window.center()?;}
            window.show()?;
            let close_control=control.clone();let close_window=window.clone();
            let minimized = AtomicBool::new(false);
            window.on_window_event(move |event| match event {
                tauri::WindowEvent::CloseRequested { api, .. } => {
                    if close_control.ready.load(Ordering::SeqCst) {
                        api.prevent_close();
                        let _ = close_window.emit("inkdesk-close", ());
                    }
                }
                tauri::WindowEvent::Resized(_) | tauri::WindowEvent::Focused(_) => {
                    if let Ok(now) = close_window.is_minimized() {
                        let previous = minimized.swap(now, Ordering::Relaxed);
                        platforms::window_visibility(&close_window, !previous, !now);
                    }
                }
                _ => {}
            });
            Ok(())
        }).build(tauri::generate_context!()).expect("无法打开光猫阅读的桌面窗口");
    app.run(|_, _| {});
}
