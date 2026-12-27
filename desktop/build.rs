fn main() {
    println!("cargo:rerun-if-changed=platforms.json");
    println!("cargo:rerun-if-changed=icons/icon.ico");
    println!("cargo:rerun-if-changed=icons/icon.png");
    tauri_build::try_build(tauri_build::Attributes::new().app_manifest(
        tauri_build::AppManifest::new().commands(&[
            "pick_file",
            "pick_book_files",
            "pick_book_folder",
            "pick_book_cover",
            "pick_font_file",
            "list_system_fonts",
            "open_web_link",
            "platform_tab",
            "open_data",
            "storage_info",
            "open_storage_location",
            "save_markdown_export",
            "finish_exit",
            "mark_ready",
            "set_window_palette",
            "pick_comics",
        ]),
    ))
    .expect("无法生成 光猫阅读 原生命令权限");
}
