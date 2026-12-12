<div align="center">

<img src="desktop/loading/icon.svg" width="68" alt="" />

# 光猫阅读 InkDesk

**把想读的书、在追的漫画和自己写的故事收在一处**

Windows 桌面 · 私人书架 · 沉浸阅读 · 离线漫画 · 章节历史

[![CI](https://github.com/whywuhaoyu/InkDesk/actions/workflows/ci.yml/badge.svg)](https://github.com/whywuhaoyu/InkDesk/actions/workflows/ci.yml)
[![预览版本](https://img.shields.io/badge/version-v0.1.0-5d6b57?style=flat-square&labelColor=252a25)](docs/releases/v0.1.0.md)
[![平台](https://img.shields.io/badge/platform-Windows%20x64-396794?style=flat-square&labelColor=252a25)](BUILD.md)
[![下载](https://img.shields.io/github/downloads/whywuhaoyu/InkDesk/total?label=downloads&style=flat-square&labelColor=252a25&color=6c5b7b)](https://github.com/whywuhaoyu/InkDesk/releases)
[![许可](https://img.shields.io/badge/license-MIT-815f36?style=flat-square&labelColor=252a25)](LICENSE)

[下载与安装](#下载与安装) · [书架](#按你习惯的方式找书) · [小说阅读](#安静地读一本书) · [漫画](#在本机读漫画) · [原创写作](#从灵感写到成稿) · [使用说明](docs/使用说明.md) · [更新记录](CHANGELOG.md) · [反馈问题](https://github.com/whywuhaoyu/InkDesk/issues)

<br />

<img src="docs/assets/hero-showcase.png" alt="光猫阅读最近页，从雾港来信第七章接着读，或回到最近写的故事" width="100%" />

<sub>本页展示 main 分支在 Windows 上的实机画面。已发布的 v0.1.0 仍叫「闲卷」，尚未包含新版书架。更名后原书库和备份可继续使用。</sub>

</div>

---

## 一打开就能接着读

上次读到《雾港来信》第 7 章，书里那封信还没拆开。打开光猫阅读，点「继续阅读」，就回到离开时的位置。最近看过的漫画、正在写的作品也在旁边。

第一次打开是空书架。可以从一份本地 TXT 开始，或直接新建作品。截图使用本项目的虚构小说、书封和示例漫画，不会写入你的书库。

## 按你习惯的方式找书

记得封面，忘了书名？切到「纯封面」，每行摆几本由你定。想从一堆长书名里找出正在读的那本，切到「列表」看章节，或用「表格」对照作者、分类和进度。切换视图时，书架会尽量留住你刚看到的那本书。

![在同一批书中切换宫格、纯封面、列表和表格，再按分组找书](docs/assets/shelf.gif)

查看原图　[宫格](docs/assets/bookshelf.png) · [纯封面](docs/assets/shelf-covers.png) · [列表](docs/assets/shelf-list.png) · [表格](docs/assets/shelf-table.png)

《雾港来信》可以放在「短篇小说」分类，同时加入「周末慢读」和「海边故事」两个分组。把封面拖到侧栏就能整理，选错了可以撤销。[整理和筛选书架](docs/使用说明.md#筛选书籍和漫画)

## 安静地读一本书

![从最近阅读打开小说，查阅目录，试用护眼和黑夜主题](docs/assets/reader.gif)

- **打开和整理**　导入 TXT、EPUB 或 PDF。按分类收书，用搜索找书，需要时可以从回收站还原。
- **阅读**　正文按版芯居中排布。把鼠标移到窗口边缘唤出工具，切换章节、翻页或连续滚动。
- **排版**　调整字体、字号、行距、段距、页边留白和亮度。可以只改当前这本，也可以让它跟随全局设置。
- **再读**　把当前位置加入书签，选中文字保留摘录，收集的段落可导出为 Markdown。PDF 使用独立的页面、缩放和文本选择工具。

| 浅色书页 | 黑夜书页 |
| --- | --- |
| [![第七章 灯塔，浅色阅读](docs/assets/novel.png)](docs/assets/novel.png) | [![第七章 灯塔，黑夜阅读](docs/assets/night.png)](docs/assets/night.png) |

左侧的书页竖线和右侧双线与「排版 → 主题 → 书页阴影」联动。喜欢平整背景时可以主动关掉。

## 在本机读漫画

![阅读原创示例归岸，放大灯塔、恢复缩放并打开阅读设置](docs/assets/comic.gif)

图片目录和漫画压缩包可以保留原位置，或复制入库。单页、双页、连续和长条布局适合不同作品。大图可以放大查看局部，再回到整页。

**联网由你打开。** 需要追更时，再添加有权使用的来源并启用。订阅检查和下载分别管理。出门前先确认要读的章节已经下载完成。

[查看漫画原图](docs/assets/comic-view.png) · [格式和来源配置](docs/漫画格式.md) · [离线文件怎样备份](docs/离线备份.md)

## 从灵感写到成稿

建一部作品，先写下人物和大纲，再按章推进。打开正文时可以一边写，一边看设定。切回作品列表，下一次还能从上次编辑的章节接着写。

![保存一段正文，打开历史，把旧版本放回编辑器，确认后再导出](docs/assets/writing.gif)

| 作品目录 | 正文章节 |
| --- | --- |
| [![作品与最近的章节](docs/assets/works.png)](docs/assets/works.png) | [![目录、编辑区和参考栏](docs/assets/chapters.png)](docs/assets/chapters.png) |

正文保留[可预览的历史版本](docs/assets/history.png)。恢复时先放入编辑器，核对后再保存。想留一份通用格式的作品，可以导出 TXT 或 Markdown。

用不上模型时，所有手工阅读和写作功能都可以独立使用。开启助手后，候选文字和正式正文仍然分开。详见[作品历史与导出](docs/作品历史.md)和[写作助手](docs/写作助手.md)。

## 数据在本机

在「设置 → 数据与备份」创建[完整备份](docs/assets/backup.png)。备份包含托管文件和已经下载的离线漫画页。引用原位置的漫画需要另存原件，或在创建时勾选一并备份。恢复前可以核对文件数量和离线页数。

[数据与隐私](docs/数据与隐私.md) · [迁移与恢复](docs/迁移与恢复.md)

## 下载与安装

1. 在 [GitHub Releases](https://github.com/whywuhaoyu/InkDesk/releases) 选择标有 **Pre-release** 的 v0.1.0，下载 [Windows x64 压缩包](https://github.com/whywuhaoyu/InkDesk/releases/download/v0.1.0/InkDesk-v0.1.0-windows-x64.zip) 和同版本的 [SHA-256 校验文件](https://github.com/whywuhaoyu/InkDesk/releases/download/v0.1.0/InkDesk-v0.1.0-SHA256SUMS.txt)。
2. 在 PowerShell 中执行下方命令，与校验文件中 ZIP 对应行的 SHA-256 比对。
3. 把压缩包完整解压到新目录，保留 `backend` 和 `third-party`。启动 `InkDesk.exe`，程序会自动启动本机服务。

```powershell
Get-FileHash .\InkDesk-v0.1.0-windows-x64.zip -Algorithm SHA256
```

需要 Windows x64 和 Microsoft Edge WebView2 Runtime。发布包无需另装 Python、Node.js 或 Rust。预览版没有代码签名，第一次使用建议先试用示例，升级前请备份自己的数据。

新库默认不启动外部来源和模型。希望试用图中的新版书架，可以[从源码构建](#从源码构建)，再按构建说明在单独目录生成演示书库。

## 从源码构建

使用 PowerShell 7、Python 3.12 x64、Node.js 22 和 Rust MSVC 工具链。

```powershell
git clone https://github.com/whywuhaoyu/InkDesk.git
Set-Location InkDesk
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
pwsh -NoProfile -File scripts/build.ps1 -Python .\.venv\Scripts\python.exe
```

最后一行的 `PACKAGE=` 给出便携目录。[构建说明](BUILD.md) 还介绍如何生成演示数据、运行测试和复核发行包。

## 参与贡献

可通过 [Issues](https://github.com/whywuhaoyu/InkDesk/issues) 提交问题和改进建议。提交代码前请阅读[贡献指南](CONTRIBUTING.md)和[架构说明](docs/架构说明.md)。涉及隐私或安全的问题请按[安全说明](SECURITY.md)处理。

## 开源许可

原创代码和随附的原创示例采用 [MIT](LICENSE)。项目保留来自 StudyDesk 的版权声明。依赖及素材各有授权，详见[第三方许可和来源](docs/third-party/README.md)。请勿把个人备份、授权内容或凭据提交到仓库。
