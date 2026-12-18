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
mod platforms;

const DEFAULT_PORT: u16 = 18772;
fn load_portable_env() {
    let Some(exe) = env::current_exe().ok() else {
        return;
    };
    let Some(dir) = exe.parent() else { return };
    let env_file = dir.join("inkdesk.env");
    let Ok(content) = fs::read_to_string(&env_file) else {
        return;
    };
    for raw in content.lines() {
        let line = raw.trim().trim_start_matches('\u{feff}');
        if line.is_empty() || line.starts_with('#') {
            continue;
        }
        let Some((k, v)) = line.split_once('=') else {
            continue;
        };
        let key = k.trim();
        if !key.starts_with("INKDESK_") || env::var_os(key).is_some_and(|val| !val.is_empty()) {
            continue;
        }
        let mut val = v.trim();
        if val.len() >= 2
            && ((val.starts_with('"') && val.ends_with('"'))
                || (val.starts_with('\'') && val.ends_with('\'')))
        {
            val = &val[1..val.len() - 1];
        }
        if !val.is_empty() {
            env::set_var(key, val);
        }
    }
}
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
    stream.read_to_string(&mut output).ok()?;
    Some(output)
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
        let parent = path.parent().ok_or("导出位置无效")?.to_path_buf();
        let stem = path
            .file_stem()
            .and_then(|s| s.to_str())
            .unwrap_or("学习笔记")
            .to_string();
        for index in 0..1000 {
            let candidate = if index == 0 {
                path.clone()
            } else {
                parent.join(format!("{stem} ({index}).{extension}"))
            };
            match OpenOptions::new()
                .write(true)
                .create_new(true)
                .open(&candidate)
            {
                Ok(mut file) => {
                    file.write_all(body.as_bytes())
                        .and_then(|_| file.sync_all())
                        .map_err(|e| format!("导出未完成，请检查目标目录：{e}"))?;
                    return Ok(Some(candidate.to_string_lossy().to_string()));
                }
                Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => continue,
                Err(e) => return Err(format!("无法保存文件：{e}")),
            }
        }
        Err("同名文件过多，请选择其他文件名".to_string())
    })
    .await
    .map_err(|e| e.to_string())?
}

#[tauri::command]
fn mark_ready(control: State<Control>) {
    control.ready.store(true, Ordering::SeqCst);
}

#[tauri::command]
async fn finish_exit(app: tauri::AppHandle, control: State<'_, Control>) -> Result<(), String> {
    let state = control.inner().clone();
    tauri::async_runtime::spawn_blocking(move || {
        let deadline = Instant::now() + Duration::from_secs(15);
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

fn main() {
    load_portable_env();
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
        .invoke_handler(tauri::generate_handler![pick_file,pick_book_files,pick_book_folder,pick_book_cover,pick_font_file,list_system_fonts,open_web_link,platforms::platform_tab,open_data,storage_info,open_storage_location,save_markdown_export,finish_exit,mark_ready,pick_comics])
        .setup(move |app|{
            let control=setup_control.clone();
            app.add_capability(include_str!("main-capability.json").replace("APPPORT",&control.port.to_string()))?;
            let monitor=app.primary_monitor()?;
            // 按工作区和 DPI 限制初始客户区，给标题栏、边框及任务栏留出空间。
            let (width,height)=monitor.as_ref().map(|m|{
                let area=m.work_area();let scale=m.scale_factor();
                (1440_f64.min((area.size.width as f64/scale-48.).max(1.)),900_f64.min((area.size.height as f64/scale-72.).max(1.)))
            }).unwrap_or((1360.,840.));
            let allowed_port=control.port;
            let window=WebviewWindowBuilder::new(app,"main",WebviewUrl::App("index.html".into()))
                .title("光猫阅读").decorations(true).visible(false).inner_size(width,height).min_inner_size(830_f64.min(width),580_f64.min(height))
                // 书架和设置页共用 HTML5 拖放。外部文件路径由 WebView2 的文件对象提供。
                .disable_drag_drop_handler()
                .data_directory(control.root.join("runtime").join("webview"))
                .on_navigation(move |url|(url.scheme()=="tauri"&&url.host_str()==Some("localhost"))||(url.scheme()=="http"&&url.host_str()==Some("tauri.localhost"))||(url.scheme()=="http"&&url.host_str()==Some("127.0.0.1")&&url.port()==Some(allowed_port)))
                .on_page_load(|window,payload|{
                    // 新文档替换旧页面后，等待它注册关闭监听并调用 mark_ready。
                    if matches!(payload.event(),tauri::webview::PageLoadEvent::Started){
                        window.state::<Control>().ready.store(false,Ordering::SeqCst);
                        platforms::close_all();
                    }
                })
                .build()?;
            book_drop::attach(&window,allowed_port);
            if let Some(m)=monitor {
                let area=m.work_area();let outer=window.outer_size()?;
                window.set_position(tauri::PhysicalPosition::new(area.position.x+(area.size.width.saturating_sub(outer.width)/2) as i32,area.position.y+(area.size.height.saturating_sub(outer.height)/2) as i32))?;
            }else{window.center()?;}
            window.show()?;
            let close_control=control.clone();let close_window=window.clone();
            window.on_window_event(move |event|{if let tauri::WindowEvent::CloseRequested{api,..}=event{
                if close_control.ready.load(Ordering::SeqCst){api.prevent_close();let _=close_window.emit("inkdesk-close",());}
            }});
            let launch_port=control.port;
            thread::spawn(move ||{
                let result=(||->Result<(),String>{
                    let exe=env::current_exe().map_err(|e|e.to_string())?;
                    let backend=exe.parent().ok_or("程序目录无效")?.join("backend").join("glowcatreader-server.exe");
                    if !backend.is_file(){return Err("缺少随程序交付的 backend/glowcatreader-server.exe，请重新完整部署程序目录。".into())}
                    fs::create_dir_all(control.root.join("logs")).map_err(|e|e.to_string())?;
                    let log=OpenOptions::new().create(true).append(true).open(control.root.join("logs").join("server-console.log")).map_err(|e|e.to_string())?;
                    let child=Command::new(backend).arg("--data").arg(&control.root).arg("--port").arg(launch_port.to_string()).arg("--parent").arg(std::process::id().to_string())
                        .creation_flags(0x08000000).stdout(Stdio::from(log.try_clone().map_err(|e|e.to_string())?)).stderr(Stdio::from(log)).spawn().map_err(|e|e.to_string())?;
                    let expected=child.id();*control.child.lock().map_err(|_|"启动状态不可用")?=Some(child);
                    // 旧库升级先完成本地备份。后台还活着就继续检查，不能在备份未结束时放弃页面导航。
                    let startup=Instant::now();let mut waiting_notice=false;
                    let url=format!("http://127.0.0.1:{launch_port}/?v={}", env!("CARGO_PKG_VERSION"));
                    loop {if !control.child_running(){return Err("本地服务未能启动。已有数据未清空，请查看数据目录 logs/server-console.log。".into())}
                        if !waiting_notice&&startup.elapsed()>=Duration::from_secs(40){set_message(&window,"正在准备本地数据，请稍候。",false);waiting_notice=true;}
                        if let Some(response)=request(launch_port,"/api/health"){if let Some(body)=response.split("\r\n\r\n").nth(1){if let Ok(value)=serde_json::from_str::<serde_json::Value>(body){if value["app"]=="InkDesk"&&value["pid"]==expected{window.navigate(url.parse().map_err(|_|"工作台地址无效")?).map_err(|e|e.to_string())?;return Ok(())}}}}
                        thread::sleep(Duration::from_millis(250));}
                })();if let Err(error)=result{set_message(&window,&error,true)}
            });Ok(())
        }).build(tauri::generate_context!()).expect("无法打开光猫阅读的桌面窗口");
    app.run(|_, _| {});
}
