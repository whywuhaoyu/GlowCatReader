//! NSIS 解压到专用临时目录后调用。只替换本次清单列出的文件，不复制或清理整个用户目录。
#![windows_subsystem = "windows"]
use std::{
    env, fs,
    fs::OpenOptions,
    io::{self, Read, Write},
    os::windows::fs::{MetadataExt, OpenOptionsExt},
    path::{Component, Path, PathBuf},
};

const MANIFEST: &str = include_str!(env!("GLOWCAT_INSTALL_LIST"));
const HOST: &str = "GlowCatReader.exe";
const SERVER: &str = "backend/glowcatreader-server.exe";
const WORK: &str = ".glowcat-upgrade-v1";
type Result<T> = io::Result<T>;

fn ensure(ok: bool) -> Result<()> {
    if ok {
        Ok(())
    } else {
        Err(io::Error::other("invalid installation target"))
    }
}

fn exists(path: &Path) -> Result<bool> {
    match fs::symlink_metadata(path) {
        Ok(meta) => {
            ensure(meta.file_attributes() & 0x400 == 0)?;
            Ok(true)
        }
        Err(e) if e.kind() == io::ErrorKind::NotFound => Ok(false),
        Err(e) => Err(e),
    }
}

fn same(left: &Path, right: &Path) -> Result<bool> {
    Ok(fs::metadata(left)?.len() == fs::metadata(right)?.len()
        && fs::read(left)? == fs::read(right)?)
}

fn move_to(from: &Path, to: &Path) -> Result<()> {
    ensure(!exists(to)?)?;
    // Rust 的 Windows rename 会覆盖同名目标，显式使用不允许覆盖的 MoveFileW。
    use std::os::windows::ffi::OsStrExt;
    #[link(name = "kernel32")]
    extern "system" {
        fn MoveFileW(from: *const u16, to: *const u16) -> i32;
    }
    let wide = |p: &Path| p.as_os_str().encode_wide().chain([0]).collect::<Vec<_>>();
    if unsafe { MoveFileW(wide(from).as_ptr(), wide(to).as_ptr()) } == 0 {
        return Err(io::Error::last_os_error());
    }
    Ok(())
}

struct File {
    source: PathBuf,
    target: PathBuf,
    next: PathBuf,
    old: PathBuf,
}

fn rollback(files: &[File], switching: &Path) -> Result<()> {
    // 新入口尚未发布。先恢复依赖，最后恢复旧入口。回滚本身中断也可再次执行。
    for entry in files.iter().rev() {
        if !exists(&entry.next)? {
            ensure(same(&entry.target, &entry.source)?)?;
            move_to(&entry.target, &entry.next)?;
        }
        if exists(&entry.old)? {
            move_to(&entry.old, &entry.target)?;
        }
    }
    fs::remove_file(switching)
}

fn switch(files: &[File], switching: &Path) -> Result<()> {
    // 只有全部暂存成功才写切换标记。切换阶段目录内没有可误启动的新旧混合入口。
    fs::File::create_new(switching)?.sync_all()?;
    for (i, entry) in files.iter().enumerate() {
        if exists(&entry.target)? {
            move_to(&entry.target, &entry.old)?;
        }
        if i != 0 {
            move_to(&entry.next, &entry.target)?;
        }
    }
    move_to(&files[0].next, &files[0].target)
}

fn install(payload: &Path, root: &Path) -> Result<()> {
    ensure(root.is_absolute() && root.parent().is_some() && !root.starts_with(payload))?;
    for ancestor in root.ancestors() {
        exists(ancestor)?;
    }
    fs::create_dir_all(root)?;
    let work = root.join(WORK);
    let marker = work.join("owner");
    let switching = work.join("switching");
    let mut files = vec![];
    for (i, name) in MANIFEST.lines().skip(1).enumerate() {
        let relative = Path::new(name);
        ensure(
            relative
                .components()
                .all(|c| matches!(c, Component::Normal(_))),
        )?;
        let source = payload.join(relative);
        ensure(source.is_file() && exists(&source)?)?;
        let mut target = root.to_path_buf();
        for part in relative.components() {
            target.push(part);
            exists(&target)?;
        }
        files.push(File {
            source,
            target,
            next: work.join(format!("{i}.new")),
            old: work.join(format!("{i}.old")),
        });
    }
    ensure(
        files.len() >= 4 && files[0].target == root.join(HOST) && payload.join(SERVER).is_file(),
    )?;
    let resume = exists(&work)?;
    if !resume {
        if root.join(HOST).is_file() {
            ensure(root.join(SERVER).is_file())?;
        } else {
            for name in [HOST, "LICENSE", "backend", "third-party"] {
                ensure(!exists(&root.join(name))?)?;
            }
        }
        fs::create_dir(&work)?;
    }
    // 锁仅覆盖这份安装记录。遇到其他构建的未完成记录，要求原安装包先行恢复。
    exists(&marker)?;
    let mut lock = OpenOptions::new()
        .read(true)
        .write(true)
        .share_mode(0)
        .create_new(!resume)
        .open(&marker)?;
    if resume {
        let mut owner = String::new();
        lock.read_to_string(&mut owner)?;
        ensure(owner == MANIFEST)?;
    } else {
        lock.write_all(MANIFEST.as_bytes())?;
        lock.sync_all()?;
    }
    for entry in &files {
        exists(&entry.next)?;
        exists(&entry.old)?;
    }
    let committed = exists(&switching)? && !exists(&files[0].next)?;
    if committed {
        for entry in &files {
            ensure(same(&entry.source, &entry.target)?)?;
        }
        fs::remove_file(&switching)?;
    } else if exists(&switching)? {
        rollback(&files, &switching)?;
    }
    let result = (|| -> Result<()> {
        if committed {
            return Ok(());
        }
        for entry in &files {
            if exists(&entry.target)? {
                // 预检独占、写保护及占用；打开时不截断原件。
                ensure(
                    entry.target.is_file()
                        && !fs::metadata(&entry.target)?.permissions().readonly(),
                )?;
                OpenOptions::new()
                    .read(true)
                    .share_mode(0)
                    .open(&entry.target)?;
            }
            if exists(&entry.next)? {
                fs::remove_file(&entry.next)?;
            }
            if exists(&entry.old)? {
                fs::remove_file(&entry.old)?;
            }
            let mut next = fs::File::create_new(&entry.next)?;
            io::copy(&mut fs::File::open(&entry.source)?, &mut next)?;
            next.sync_all()?;
            drop(next);
            ensure(same(&entry.next, &entry.source)?)?;
        }
        for entry in &files {
            fs::create_dir_all(entry.target.parent().unwrap())?;
        }
        switch(&files, &switching)?;
        fs::remove_file(&switching)
    })();
    if result.is_err() && exists(&switching)? {
        // 入口已发布时只能核对并收尾。此处再回滚可能拆掉正在使用的新程序。
        if !exists(&files[0].next)? {
            return result;
        }
        rollback(&files, &switching)?;
    }
    if result.is_err()
        && !exists(&files[0].target)?
        && (exists(&root.join("backend"))? || exists(&root.join("third-party"))?)
    {
        // 全新安装中断后可能已有空子目录。保存归属，允许同一个安装包继续。
        return result;
    }
    for entry in &files {
        for path in [&entry.next, &entry.old] {
            if exists(path)? {
                fs::remove_file(path)?;
            }
        }
    }
    drop(lock);
    fs::remove_file(marker)?;
    fs::remove_dir(work)?;
    result
}

fn main() {
    // 仅允许 NSIS 在同目录投放的已核对清单和 payload，外部不能指定复制来源。
    let args: Vec<_> = env::args_os().collect();
    let result = (|| -> Result<()> {
        ensure(args.len() == 2)?;
        let exe = env::current_exe()?;
        install(&exe.with_file_name("payload"), Path::new(&args[1]))
    })();
    if result.is_err() {
        std::process::exit(2);
    }
}
