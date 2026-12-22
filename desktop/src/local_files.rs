//! 启动配置和用户主动导出。配置无法读取时不切换书库，写完后才发布正式文件。
use std::{
    env, fs, io,
    path::{Path, PathBuf},
};

pub fn load_portable_env() -> Result<(), &'static str> {
    let exe = env::current_exe().map_err(|_| "无法确认程序所在目录，请检查安装位置。")?;
    let file = exe.parent().ok_or("无法确认程序所在目录。")?.join("inkdesk.env");
    for (key, value) in read_portable_env(&file)? {
        if !env::var_os(&key).is_some_and(|current| !current.is_empty()) {
            env::set_var(key, value);
        }
    }
    Ok(())
}

fn read_portable_env(path: &Path) -> Result<Vec<(String, String)>, &'static str> {
    let access = "无法读取程序旁的 inkdesk.env，请检查文件占用和读取权限后重新打开。";
    let invalid = "程序旁的 inkdesk.env 格式有误，请检查配置并以 UTF-8 编码保存后重新打开。";
    match fs::symlink_metadata(path) {
        Err(e) if e.kind() == io::ErrorKind::NotFound => return Ok(Vec::new()),
        Err(_) => return Err(access),
        _ => {}
    }
    let text = fs::read_to_string(path).map_err(|e| {
        if e.kind() == io::ErrorKind::InvalidData { invalid } else { access }
    })?;
    if text.contains('\0') {
        return Err(invalid);
    }
    let mut values = vec![];
    for raw in text.lines() {
        let line = raw.trim().trim_start_matches('\u{feff}').trim();
        if !line.starts_with("INKDESK_") {
            continue;
        }
        let (key, raw_value) = line.split_once('=').ok_or(invalid)?;
        let key = key.trim();
        let mut value = raw_value.trim();
        if value.starts_with(['"', '\'']) {
            if value.len() < 2 || value.as_bytes().first() != value.as_bytes().last() {
                return Err(invalid);
            }
            value = &value[1..value.len() - 1];
        }
        if !value.is_empty() {
            values.push((key.to_owned(), value.to_owned()));
        }
    }
    Ok(values)
}

pub fn publish_export(
    path: &Path,
    write_and_sync: impl FnOnce(&mut fs::File) -> io::Result<()>,
) -> Result<PathBuf, String> {
    let parent = path.parent().ok_or("导出位置无效")?;
    let stem = path.file_stem().and_then(|s| s.to_str()).unwrap_or("导出内容");
    let extension = path.extension().and_then(|s| s.to_str()).ok_or("导出格式无效")?;
    let mut pending = tempfile::Builder::new().prefix(".glowcat-").suffix(".pending")
        .tempfile_in(parent).map_err(|_| "无法在所选目录创建文件，请检查写入权限。")?;
    write_and_sync(pending.as_file_mut()).map_err(|_| "导出未完成，请检查目录权限和可用空间。")?;
    for index in 0..1000 {
        let candidate = if index == 0 {
            path.to_path_buf()
        } else {
            parent.join(format!("{stem} ({index}).{extension}"))
        };
        match pending.persist_noclobber(&candidate) {
            Ok(_) => return Ok(candidate),
            Err(err) if err.error.kind() == io::ErrorKind::AlreadyExists => pending = err.file,
            Err(_) => return Err("无法发布导出文件，请检查目录权限和文件占用。".into()),
        }
    }
    Err("同名文件过多，请选择其他文件名。".into())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Write;

    #[test]
    fn only_absent_config_uses_defaults() {
        let dir = tempfile::tempdir().unwrap();
        let file = dir.path().join("inkdesk.env");
        assert!(read_portable_env(&file).unwrap().is_empty());
        fs::write(&file, b"\xff\xfe").unwrap();
        assert!(read_portable_env(&file).unwrap_err().contains("UTF-8"));
        fs::write(&file, "INKDESK_DATA=\"case-private").unwrap();
        assert!(!read_portable_env(&file).unwrap_err().contains("case-private"));
        fs::write(&file, "\u{feff}INKDESK_DATA = 'E:\\独立 书库'\r\n# 注释\nOTHER=ok").unwrap();
        assert_eq!(read_portable_env(&file).unwrap(), vec![("INKDESK_DATA".into(), "E:\\独立 书库".into())]);
        assert!(read_portable_env(dir.path()).is_err());
    }

    #[test]
    fn failed_export_leaves_no_final_file() {
        let dir = tempfile::tempdir().unwrap();
        let file = dir.path().join("笔记.md");
        for bytes in [b"partial".as_slice(), b"whole".as_slice()] {
            assert!(publish_export(&file, |output| {
                output.write_all(bytes)?;
                assert!(!file.exists());
                Err(io::Error::other("interrupted"))
            }).is_err());
            assert_eq!(fs::read_dir(dir.path()).unwrap().count(), 0);
        }
    }

    #[test]
    fn concurrent_export_never_overwrites() {
        let dir = tempfile::tempdir().unwrap();
        for extension in ["md", "txt", "json"] {
            let file = dir.path().join(format!("摘录.{extension}"));
            fs::write(&file, "原有文件").unwrap();
            let save = || publish_export(&file, |out| {
                out.write_all("书中原句".as_bytes())?;
                out.sync_all()
            }).unwrap();
            std::thread::scope(|s| {
                let task = s.spawn(save);
                let first = save();
                let second = task.join().unwrap();
                assert_ne!(first, second);
                assert_eq!(fs::read_to_string(&file).unwrap(), "原有文件");
                for name in [first, second] {
                    assert_eq!(fs::read_to_string(name).unwrap(), "书中原句");
                }
            });
        }
    }
}
