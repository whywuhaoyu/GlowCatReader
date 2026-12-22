//! 官方网页由独立的 WebView2 控件显示。控件不加载主窗口的 IPC、文件拖放和初始化脚本。
use serde_json::{json, Value};
use std::{cell::RefCell, collections::HashMap, rc::Rc};
use tauri::{Emitter, Url, WebviewWindow};
use webview2_com::{
    take_pwstr, CreateCoreWebView2ControllerCompletedHandler, DownloadStartingEventHandler,
    Microsoft::Web::WebView2::Win32::*, NavigationCompletedEventHandler,
    NavigationStartingEventHandler, NewWindowRequestedEventHandler, PermissionRequestedEventHandler,
    SourceChangedEventHandler, WebResourceRequestedEventHandler,
};
use windows::{
    core::{w, Interface, Result as WinResult, HSTRING, PWSTR},
    Win32::{
        Foundation::{HWND, RECT},
        System::SystemServices::SS_NOTIFY,
        UI::WindowsAndMessaging::{
            CreateWindowExW, DestroyWindow, SetWindowPos, ShowWindow, HWND_TOP, SWP_NOACTIVATE,
            SWP_SHOWWINDOW, SW_HIDE, WINDOW_STYLE, WS_CHILD, WS_CLIPCHILDREN, WS_CLIPSIBLINGS,
        },
    },
};

// 网页和主界面需要各自的宿主。共用 Wry 的 HWND 时，主界面会遮住已加载的网页。
struct Host(HWND);

impl Drop for Host {
    fn drop(&mut self) {
        unsafe { let _ = DestroyWindow(self.0); }
    }
}

// 创建回调也持有宿主。快速关闭标签时，等旧控制器关闭后再释放对应窗口。
#[derive(Clone)]
struct Tab {
    host: Rc<Host>,
    controller: Option<ICoreWebView2Controller>,
    bounds: Option<RECT>,
}
thread_local! {
    static TABS: RefCell<HashMap<u32, Tab>> = RefCell::new(HashMap::new());
}

fn catalog(id: &str) -> Option<Value> {
    let sites: Vec<Value> = serde_json::from_str(include_str!("../platforms.json")).ok()?;
    sites.into_iter().find(|s| s["id"] == id && s["roots"].is_array())
}

fn public_host(raw: &str) -> Option<String> {
    let url = Url::parse(raw).ok()?;
    let host = url.domain()?.trim_end_matches('.').to_lowercase();
    if url.scheme() != "https" || url.port().is_some() || !url.username().is_empty()
        || url.password().is_some() || !host.contains('.') || host.ends_with(".localhost")
        || host.ends_with(".local") || host.ends_with(".internal") || host.ends_with(".lan")
        || host == "localhost" || host == "localhost.localdomain" {
        return None;
    }
    Some(host)
}

fn allowed(site: &Value, raw: &str) -> bool {
    let Some(host) = public_host(raw) else { return false };
    let login = ["open.weixin.qq.com", "openmobile.qq.com", "graph.qq.com", "xui.ptlogin2.qq.com",
        "ui.ptlogin2.qq.com", "ssl.ptlogin2.qq.com", "passport.weibo.com", "api.weibo.com"];
    login.contains(&host.as_str()) || site["roots"].as_array().is_some_and(|roots| {
        roots.iter().filter_map(Value::as_str)
            .any(|r| host == r || host.ends_with(&format!(".{r}")))
    })
}

fn report(window: &WebviewWindow, id: u32, status: &str, host: &str) {
    // 只发送来源域名，绝不把账号回调中的路径、参数或网页内容带回主窗口。
    let _ = window.emit("platform-status", json!({"id":id, "status":status, "host":host}));
}

fn layout(tab: &Tab) -> WinResult<()> {
    if let Some(c) = &tab.controller {
        unsafe {
            if let Some(rect) = tab.bounds {
                let width = rect.right - rect.left;
                let height = rect.bottom - rect.top;
                // 宿主使用主窗客户区坐标，WebView2 使用宿主内部坐标。
                c.SetBounds(RECT { left: 0, top: 0, right: width, bottom: height })?;
                SetWindowPos(tab.host.0, Some(HWND_TOP), rect.left, rect.top, width, height,
                             SWP_NOACTIVATE | SWP_SHOWWINDOW)?;
                c.NotifyParentWindowPositionChanged()?;
                c.SetIsVisible(true)?;
            } else {
                let _ = ShowWindow(tab.host.0, SW_HIDE);
                c.SetIsVisible(false)?;
            }
        }
    }
    Ok(())
}

// 先收起其他宿主，再布置当前标签。某个控制器失效时，保留它自己的编号并继续。
fn arrange_tabs(ids: impl IntoIterator<Item = u32>, active: u32,
                mut apply: impl FnMut(u32, bool) -> bool) -> Vec<u32> {
    let mut failed = Vec::new();
    let mut found = false;
    for key in ids {
        if key == active {
            found = true;
        } else if !apply(key, false) {
            failed.push(key);
        }
    }
    if found && !apply(active, true) {
        failed.push(active);
    }
    failed
}

pub fn close_all() {
    let tabs = TABS.with(|t| t.take());
    for tab in tabs.into_values() {
        if let Some(c) = tab.controller { let _ = unsafe { c.Close() }; }
    }
}

fn remove(id: u32) {
    let tab = TABS.with(|t| t.borrow_mut().remove(&id));
    if let Some(c) = tab.as_ref().and_then(|t| t.controller.as_ref()) {
        let _ = unsafe { c.Close() };
    }
}

fn initialize(window: &WebviewWindow, env: &ICoreWebView2Environment, id: u32, site: Value,
              c: &ICoreWebView2Controller) -> WinResult<()> {
    let url = format!("https://{}{}", site["host"].as_str().unwrap_or_default(),
        site["path"].as_str().unwrap_or("/"));
    unsafe {
        c.SetIsVisible(false)?;
        c.cast::<ICoreWebView2Controller4>()?.SetAllowExternalDrop(false)?;
        let page = c.CoreWebView2()?;
        let s = page.Settings()?;
        s.SetAreHostObjectsAllowed(false)?;
        s.SetIsWebMessageEnabled(false)?;
        s.SetAreDevToolsEnabled(false)?;
        s.SetAreDefaultContextMenusEnabled(false)?;
        s.SetIsStatusBarEnabled(false)?;
        let s4: ICoreWebView2Settings4 = s.cast()?;
        s4.SetIsPasswordAutosaveEnabled(false)?;
        s4.SetIsGeneralAutofillEnabled(false)?;
        page.add_PermissionRequested(&PermissionRequestedEventHandler::create(Box::new(|_, args| {
            if let Some(a) = args { a.SetState(COREWEBVIEW2_PERMISSION_STATE_DENY)?; }
            Ok(())
        })), &mut 0)?;
        let out = window.clone();
        page.cast::<ICoreWebView2_4>()?.add_DownloadStarting(
            &DownloadStartingEventHandler::create(Box::new(move |_, args| {
                if let Some(a) = args { a.SetCancel(true)?; a.SetHandled(true)?; }
                report(&out, id, "download", "");
                Ok(())
            })), &mut 0)?;
        let origin = site.clone();
        let out = window.clone();
        page.add_NavigationStarting(&NavigationStartingEventHandler::create(Box::new(move |_, args| {
            if let Some(a) = args {
                let mut raw = PWSTR::null();
                a.Uri(&mut raw)?;
                let uri = take_pwstr(raw);
                if !allowed(&origin, &uri) {
                    a.SetCancel(true)?;
                    report(&out, id, "blocked", "");
                } else {
                    report(&out, id, "loading", "");
                }
            }
            Ok(())
        })), &mut 0)?;
        page.add_FrameNavigationStarting(&NavigationStartingEventHandler::create(Box::new(|_, args| {
            if let Some(a) = args {
                let mut raw = PWSTR::null();
                a.Uri(&mut raw)?;
                let uri = take_pwstr(raw);
                if uri != "about:blank" && uri != "about:srcdoc" && public_host(&uri).is_none() {
                    a.SetCancel(true)?;
                }
            }
            Ok(())
        })), &mut 0)?;
        let environment = env.clone();
        page.AddWebResourceRequestedFilter(w!("*"), COREWEBVIEW2_WEB_RESOURCE_CONTEXT_ALL)?;
        page.add_WebResourceRequested(&WebResourceRequestedEventHandler::create(Box::new(move |_, args| {
            if let Some(a) = args {
                let mut raw = PWSTR::null();
                a.Request()?.Uri(&mut raw)?;
                let uri = take_pwstr(raw);
                if !uri.starts_with("data:") && !uri.starts_with("blob:https://")
                    && public_host(&uri).is_none() {
                    let response = environment.CreateWebResourceResponse(None, 403, w!("Forbidden"), w!(""))?;
                    a.SetResponse(&response)?;
                }
            }
            Ok(())
        })), &mut 0)?;
        let out = window.clone();
        page.add_NewWindowRequested(&NewWindowRequestedEventHandler::create(Box::new(move |sender, args| {
            if let Some(a) = args {
                a.SetHandled(true)?;
                let mut raw = PWSTR::null();
                a.Uri(&mut raw)?;
                let uri = take_pwstr(raw);
                let mut clicked = windows::core::BOOL::default();
                a.IsUserInitiated(&mut clicked)?;
                if clicked.as_bool() && allowed(&site, &uri) {
                    if let Some(v) = sender { v.Navigate(&HSTRING::from(uri))?; }
                } else {
                    report(&out, id, "blocked", "");
                }
            }
            Ok(())
        })), &mut 0)?;
        let out = window.clone();
        page.add_SourceChanged(&SourceChangedEventHandler::create(Box::new(move |sender, _| {
            if let Some(v) = sender {
                let mut raw = PWSTR::null();
                v.Source(&mut raw)?;
                if let Some(host) = public_host(&take_pwstr(raw)) {
                    report(&out, id, "host", &host);
                }
            }
            Ok(())
        })), &mut 0)?;
        let out = window.clone();
        page.add_NavigationCompleted(&NavigationCompletedEventHandler::create(Box::new(move |_, args| {
            if let Some(a) = args {
                let mut ok = windows::core::BOOL::default();
                a.IsSuccess(&mut ok)?;
                let mut status = COREWEBVIEW2_WEB_ERROR_STATUS_UNKNOWN;
                a.WebErrorStatus(&mut status)?;
                if status != COREWEBVIEW2_WEB_ERROR_STATUS_OPERATION_CANCELED {
                    report(&out, id, if ok.as_bool() { "ready" } else { "failed" }, "");
                }
            }
            Ok(())
        })), &mut 0)?;
        page.Navigate(&HSTRING::from(url))?;
    }
    Ok(())
}

fn create(view: tauri::webview::PlatformWebview, window: WebviewWindow, id: u32, site: Value) -> WinResult<()> {
    let env = view.environment();
    let env10: ICoreWebView2Environment10 = env.cast()?;
    let main = window.hwnd().map_err(|_| windows::core::Error::empty())?;
    unsafe {
        let parent = CreateWindowExW(
            Default::default(), w!("Static"), w!(""),
            WS_CHILD | WS_CLIPCHILDREN | WS_CLIPSIBLINGS | WINDOW_STYLE(SS_NOTIFY.0),
            0, 0, 0, 0, Some(main), None, None, None,
        )?;
        let host = Rc::new(Host(parent));
        let tab = Tab { host: Rc::clone(&host), controller: None, bounds: None };
        TABS.with(|t| t.borrow_mut().insert(id, tab));
        let options = env10.CreateCoreWebView2ControllerOptions()?;
        let profile = format!("glowcat-{}", site["id"].as_str().unwrap_or_default());
        options.SetProfileName(&HSTRING::from(profile))?;
        let callback = CreateCoreWebView2ControllerCompletedHandler::create(Box::new(move |result, controller| {
            // 主文档重载或快速关开标签时，旧回调不能接管或移除新控件。
            if !TABS.with(|t| t.borrow().get(&id).is_some_and(|tab| Rc::ptr_eq(&tab.host, &host))) {
                if let Some(c) = controller { c.Close()?; }
                return Ok(());
            }
            let Some(c) = controller.filter(|_|result.is_ok()) else {
                remove(id);
                report(&window, id, "unavailable", "");
                return Ok(());
            };
            if initialize(&window, &env, id, site, &c).is_err() {
                remove(id);
                let _ = c.Close();
                report(&window, id, "unavailable", "");
                return Ok(());
            }
            let current = TABS.with(|t| {
                let mut tabs = t.borrow_mut();
                let tab = tabs.get_mut(&id).filter(|t|Rc::ptr_eq(&t.host, &host))?;
                tab.controller = Some(c.clone());
                Some(tab.clone())
            });
            let updated = if let Some(tab) = current { layout(&tab) } else { c.Close() };
            if updated.is_err() {
                remove(id);
                report(&window, id, "unavailable", "");
            }
            Ok(())
        }));
        env10.CreateCoreWebView2ControllerWithOptions(parent, &options, &callback)
    }
}

#[tauri::command]
pub async fn platform_tab(window: WebviewWindow, id: u32, action: String, platform: Option<String>,
                          bounds: Option<[i32; 4]>) -> Result<(), String> {
    let rect = bounds.filter(|[x,y,w,h]| *x >= 0 && *y >= 0 && *w > 0 && *h > 0
        && [x,y,w,h].iter().all(|v| **v <= 65535))
        .map(|[x,y,w,h]| RECT { left:x, top:y, right:x+w, bottom:y+h });
    let site = platform.as_deref().and_then(catalog);
    if window.label() != "main" || action == "open" && site.is_none() {
        return Err("该平台请使用系统浏览器打开。".into());
    }
    let handle = window.clone();
    window.with_webview(move |view| {
        if action == "clear" { close_all(); return; }
        if action == "close" { remove(id); return; }
        if action == "open" {
            let Some(site) = site else { return };
            if TABS.with(|t| t.borrow().contains_key(&id)) { return; }
            if create(view, handle.clone(), id, site).is_err() {
                remove(id);
                report(&handle, id, "unavailable", "");
            }
            return;
        }
        if action == "show" {
            let ids = TABS.with(|t| t.borrow().keys().copied().collect::<Vec<_>>());
            let failed = arrange_tabs(ids, id, |key, active| {
                // 布局和关闭可能触发 WebView2 回调，调用前释放标签表借用。
                let current = TABS.with(|t| {
                    let mut tabs = t.borrow_mut();
                    let tab = tabs.get_mut(&key)?;
                    tab.bounds = if active { rect } else { None };
                    Some(tab.clone())
                });
                let Some(tab) = current else { return true };
                if layout(&tab).is_ok() { return true; }
                unsafe { let _ = ShowWindow(tab.host.0, SW_HIDE); }
                false
            });
            for key in failed {
                remove(key);
                report(&handle, key, "layout_failed", "");
            }
            return;
        }
        let result = TABS.with(|t| -> WinResult<()> {
            let tabs = t.borrow();
            if let Some(c) = tabs.get(&id).and_then(|t| t.controller.as_ref()) {
                unsafe {
                    let page = c.CoreWebView2()?;
                    match action.as_str() {
                        "back" => {
                            let mut available = windows::core::BOOL::default();
                            page.CanGoBack(&mut available)?;
                            if available.as_bool() { page.GoBack()?; }
                        }
                        "forward" => {
                            let mut available = windows::core::BOOL::default();
                            page.CanGoForward(&mut available)?;
                            if available.as_bool() { page.GoForward()?; }
                        }
                        "reload" => page.Reload()?,
                        _ => {}
                    }
                }
            }
            Ok(())
        });
        if result.is_err() { report(&handle, id, "failed", ""); }
    }).map_err(|_|"无法连接阅读窗口，请在浏览器中打开。".to_string())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn layout_failure_is_scoped_to_the_broken_tab() {
        for ids in [[1, 2, 3], [2, 3, 1], [3, 1, 2]] {
            for active in [0, 1, 3] {
                let mut calls = Vec::new();
                let failed = arrange_tabs(ids, active, |id, show| {
                    calls.push((id, show));
                    id != 1
                });
                assert_eq!(failed, vec![1]);
                assert_eq!(calls.len(), 3);
                for id in ids {
                    assert!(calls.contains(&(id, active == id)));
                }
                if active != 0 {
                    assert_eq!(calls.last(), Some(&(active, true)));
                }
            }
        }
    }

    #[test]
    fn platform_origins_do_not_accept_lookalikes_or_local_services() {
        let s = catalog("qidian").unwrap();
        assert!(allowed(&s,"https://book.qidian.com/"));
        assert!(allowed(&s,"https://open.weixin.qq.com/"));
        assert!(catalog("ciweimao").is_none());
        for url in ["https://notqidian.com", "https://qidian.com.invalid", "http://qidian.com/",
            "https://evil@qidian.com", "https://qidian.com:8080/", "https://127.1/", "file:///test"] {
            assert!(!allowed(&s, url));
        }
        for url in ["https://localhost/", "https://ipc.localhost/", "https://[::1]/",
            "http://127.0.0.1:18772/", "https://10.0.0.2/", "tauri://localhost/"] {
            assert!(public_host(url).is_none());
        }
    }
}
