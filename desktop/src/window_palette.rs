//! 只改光猫窗口的系统标题栏，保留窗口按钮、贴靠、系统菜单及 WebView 的系统配色检测。
use windows::Win32::{
    Graphics::Dwm::{
        DwmSetWindowAttribute, DWMWA_CAPTION_COLOR, DWMWA_COLOR_DEFAULT, DWMWA_TEXT_COLOR,
        DWMWA_USE_IMMERSIVE_DARK_MODE, DWMWINDOWATTRIBUTE,
    },
    UI::{
        Accessibility::{HCF_HIGHCONTRASTON, HIGHCONTRASTW},
        WindowsAndMessaging::{SystemParametersInfoW, SPI_GETHIGHCONTRAST},
    },
};

// 主文档、嵌入式启动页均在首帧前得到同一纸色。普通网页使用独立控制器。
pub const NIGHT_START: &str = r#"(()=>{
  if(window.top!==window)return;
  const mark=()=>{if(!document.documentElement)return false;document.documentElement.dataset.nightStart='';return true};
  if(!mark()){const observer=new MutationObserver(()=>{if(mark())observer.disconnect()});observer.observe(document,{childList:true})}
})()"#;

// 仅一位外观提示，放在可重建的运行目录中。读不到时沿用系统配色。
// 通过原子替换写入，避免截断已有文件或经硬链接改到其他位置。
pub fn starts_at_night(root: &std::path::Path) -> bool {
    let path = root.join("runtime").join("startup-night");
    std::fs::symlink_metadata(&path).is_ok_and(|m| m.is_file() && m.len() == 1)
        && std::fs::read(path).is_ok_and(|bytes| bytes == b"1")
}

pub fn remember_night(root: &std::path::Path, night: bool) -> std::io::Result<()> {
    use std::io::Write;
    if night == starts_at_night(root) { return Ok(()) }
    let dir = root.join("runtime");
    let mut tmp = tempfile::NamedTempFile::new_in(&dir)?;
    tmp.write_all(if night { b"1" } else { b"0" })?;
    tmp.persist(dir.join("startup-night"))?;
    Ok(())
}

fn high_contrast() -> bool {
    let mut flags = HIGHCONTRASTW {
        cbSize: std::mem::size_of::<HIGHCONTRASTW>() as u32,
        ..Default::default()
    };
    let result = unsafe {
        SystemParametersInfoW(
            SPI_GETHIGHCONTRAST,
            flags.cbSize,
            Some(std::ptr::addr_of_mut!(flags).cast()),
            Default::default(),
        )
    };
    result.is_err() || flags.dwFlags.contains(HCF_HIGHCONTRASTON)
}

fn colors([r, g, b]: [u8; 3], system_colors: bool) -> (u32, u32, bool) {
    if system_colors {
        return (DWMWA_COLOR_DEFAULT, DWMWA_COLOR_DEFAULT, false);
    }
    // 自选阅读底色也要保证对比度。按 sRGB 相对亮度选择黑白中对比更高的文字。
    let [r_lin, g_lin, b_lin] = [r, g, b].map(|v| {
        let s = f64::from(v) / 255.0;
        if s <= 0.04045 {
            s / 12.92
        } else {
            ((s + 0.055) / 1.055).powf(2.4)
        }
    });
    let luminance = 0.2126 * r_lin + 0.7152 * g_lin + 0.0722 * b_lin;
    let dark = luminance < 0.179;
    let caption = u32::from_le_bytes([r, g, b, 0]); // COLORREF 为 0x00BBGGRR。
    (caption, if dark { 0xffffff } else { 0 }, dark)
}

pub fn apply(window: &tauri::WebviewWindow, rgb: [u8; 3]) {
    let Ok(hwnd) = window.hwnd() else { return };
    let (caption, text, dark) = colors(rgb, high_contrast());
    // Windows 11 支持精确颜色。较早系统忽略不支持的属性，沿用原生浅色或深色外观。
    let set = |attribute: DWMWINDOWATTRIBUTE, value: u32| unsafe {
        let _ = DwmSetWindowAttribute(
            hwnd,
            attribute,
            std::ptr::addr_of!(value).cast(),
            std::mem::size_of_val(&value) as u32,
        );
    };
    set(DWMWA_USE_IMMERSIVE_DARK_MODE, u32::from(dark));
    set(DWMWA_CAPTION_COLOR, caption);
    set(DWMWA_TEXT_COLOR, text);
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn caption_matches_paper_and_night_in_colorref_order() {
        assert_eq!(colors([241, 236, 224], false), (0xe0ecf1, 0, false));
        assert_eq!(colors([25, 30, 28], false), (0x1c1e19, 0xffffff, true));
        assert_eq!(colors([0, 0, 255], false), (0xff0000, 0xffffff, true));
        assert_eq!(colors([0, 255, 0], false), (0x00ff00, 0, false));
    }

    #[test]
    fn startup_color_is_local_and_reversible() {
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path();
        std::fs::create_dir(root.join("runtime")).unwrap();
        assert!(!starts_at_night(root));
        remember_night(root, true).unwrap();
        assert!(starts_at_night(root));
        remember_night(root, false).unwrap();
        assert!(!starts_at_night(root));
    }

    #[test]
    fn high_contrast_defers_to_the_system() {
        assert_eq!(
            colors([0, 0, 0], true),
            (DWMWA_COLOR_DEFAULT, DWMWA_COLOR_DEFAULT, false)
        );
    }
}
