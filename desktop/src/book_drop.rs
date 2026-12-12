use serde_json::json;
use std::path::Path;
use webview2_com::{
    take_pwstr, FrameCreatedEventHandler, FrameWebMessageReceivedEventHandler,
    Microsoft::Web::WebView2::Win32::{
        ICoreWebView2File, ICoreWebView2Frame2, ICoreWebView2WebMessageReceivedEventArgs,
        ICoreWebView2WebMessageReceivedEventArgs2, ICoreWebView2_4,
    },
};
use windows::core::{Interface, HSTRING, PWSTR};

// 主页面消息由 Tauri 的 IPC 处理。只在书架专用的同源子页面接收拖入的文件对象。
pub fn attach(window: &tauri::WebviewWindow, port: u16) {
    let result = window.with_webview(move |view| {
        let listener = FrameCreatedEventHandler::create(Box::new(move |_, args| {
            let Some(args) = args else { return Ok(()) };
            let frame = unsafe { args.Frame()? };
            let mut raw = PWSTR::null();
            unsafe { frame.Name(&mut raw)? };
            if take_pwstr(raw) != "inkdesk-book-drop" {
                return Ok(());
            }
            let listener =
                FrameWebMessageReceivedEventHandler::create(Box::new(move |sender, args| {
                    if let (Some(sender), Some(args)) = (sender, args) {
                        receive(&sender.cast()?, &args, port)?;
                    }
                    Ok(())
                }));
            // 两个监听都不持有窗口或子页面引用，分别随窗口和本次拖放子页面释放。
            unsafe {
                frame
                    .cast::<ICoreWebView2Frame2>()?
                    .add_WebMessageReceived(&listener, &mut 0)
            }
        }));
        let registered = unsafe {
            view.controller()
                .CoreWebView2()
                .and_then(|webview| webview.cast::<ICoreWebView2_4>())
                .and_then(|webview| webview.add_FrameCreated(&listener, &mut 0))
        };
        if registered.is_err() {
            eprintln!("书籍文件拖放初始化失败，请使用导入书籍。");
        }
    });
    if result.is_err() {
        eprintln!("无法连接书籍拖放窗口，请使用导入书籍。");
    }
}

fn receive(
    sender: &ICoreWebView2Frame2,
    args: &ICoreWebView2WebMessageReceivedEventArgs,
    port: u16,
) -> windows::core::Result<()> {
    let mut raw = PWSTR::null();
    unsafe { args.Source(&mut raw)? };
    if take_pwstr(raw) != format!("http://127.0.0.1:{port}/book-drop.html") {
        return Ok(());
    }
    unsafe { args.WebMessageAsJson(&mut raw)? };
    if take_pwstr(raw) != r#""inkdesk-book-drop""# {
        return Ok(());
    }
    let paths = dropped_paths(args).unwrap_or_default();
    unsafe { sender.PostWebMessageAsJson(&HSTRING::from(json!({"paths":paths}).to_string())) }
}

// 只接受系统提供的 File 对象，忽略网页消息中自行拼装的路径。
fn dropped_paths(
    args: &ICoreWebView2WebMessageReceivedEventArgs,
) -> windows::core::Result<Vec<String>> {
    let args = args.cast::<ICoreWebView2WebMessageReceivedEventArgs2>()?;
    let objects = unsafe { args.AdditionalObjects()? };
    let mut count = 0;
    unsafe { objects.Count(&mut count)? };
    if !(1..=100).contains(&count) {
        return Err(windows::Win32::Foundation::E_INVALIDARG.into());
    }
    let mut paths = Vec::with_capacity(count as usize);
    for index in 0..count {
        let item = unsafe { objects.GetValueAtIndex(index)? };
        let file = item.cast::<ICoreWebView2File>()?;
        let mut raw = PWSTR::null();
        unsafe { file.Path(&mut raw)? };
        let path = take_pwstr(raw);
        if !Path::new(&path).is_absolute() {
            return Err(windows::Win32::Foundation::E_INVALIDARG.into());
        }
        paths.push(path);
    }
    Ok(paths)
}
