<div align="center">

<img src="desktop/loading/icon.svg" width="68" alt="" />

# 光猫阅读 GlowCat Reader

**把想读的书、在追的漫画和自己写的故事收在一处**

Windows 桌面 · 本地书架 · 官方平台 · 自定义书源 · 漫画离线 · 原创写作

[![CI](https://github.com/whywuhaoyu/GlowCatReader/actions/workflows/ci.yml/badge.svg)](https://github.com/whywuhaoyu/GlowCatReader/actions/workflows/ci.yml)
[![当前版本](https://img.shields.io/badge/version-v0.2.4-5d6b57?style=flat-square&labelColor=252a25)](docs/releases/v0.2.4.md)
[![平台](https://img.shields.io/badge/platform-Windows%20x64-396794?style=flat-square&labelColor=252a25)](BUILD.md)
[![下载](https://img.shields.io/github/downloads/whywuhaoyu/GlowCatReader/total?label=downloads&style=flat-square&labelColor=252a25&color=6c5b7b)](https://github.com/whywuhaoyu/GlowCatReader/releases)
[![许可](https://img.shields.io/badge/license-MIT-815f36?style=flat-square&labelColor=252a25)](LICENSE)

[下载与安装](#下载与安装) · [书架](#按你习惯的方式找书) · [网络阅读](#在官网和光猫之间选择) · [小说阅读](#安静地读一本书) · [漫画](#在本机读漫画) · [原创写作](#从灵感写到成稿) · [使用说明](docs/使用说明.md) · [更新记录](CHANGELOG.md) · [反馈问题](https://github.com/whywuhaoyu/GlowCatReader/issues)

<br />

<img src="docs/assets/hero-showcase.png" alt="光猫阅读最近页，从雾港来信第七章接着读，或回到最近写的故事" width="100%" />

<sub>原项目名为 InkDesk。v0.2.0 起使用 GlowCat Reader，保留原书库、偏好和备份兼容性。</sub>

</div>

---

> [v0.2.4](docs/releases/v0.2.4.md) 新增独立来源中心、来源组合、五种发现页陈列和封面工坊。下方演示图来自 v0.2.3。新版操作见[从哪里开始](docs/使用说明.md#从哪里开始)。

## 一打开就能接着读

上次读到《雾港来信》第 7 章，书里那封信还没拆开。打开光猫阅读，点「继续阅读」，就回到离开时的位置。最近看过的漫画、正在写的作品也在旁边。

第一次打开是空书架。可以从一份本地 TXT 开始，或直接新建作品。截图使用本项目的虚构小说、书封和示例漫画，不会写入你的书库。

## 按你习惯的方式找书

记得封面，忘了书名？切到「纯封面」，每行摆几本由你定。想从一堆长书名里找出正在读的那本，切到「列表」看章节，或用「表格」对照作者、分类和进度。切换视图时，书架会尽量留住你刚看到的那本书。

![在同一批书中切换宫格、纯封面、列表和表格，再按分组找书](docs/assets/shelf.gif)

查看原图　[宫格](docs/assets/bookshelf.png) · [纯封面](docs/assets/shelf-covers.png) · [列表](docs/assets/shelf-list.png) · [表格](docs/assets/shelf-table.png)

《雾港来信》可以放在「短篇小说」分类，同时加入「周末慢读」和「海边故事」两个分组。把封面拖到侧栏就能整理，选错了可以撤销。[整理和筛选书架](docs/使用说明.md#筛选书籍和漫画)

## 在官网和光猫之间选择

新书库从「来源中心」按需启用。打开「发现」搜索书名、作者或逛书店。常看的十几个站可以组成一个搜索范围。小说与漫画分别设默认，临时改选不会修改默认值。多个来源失败时，已返回的结果仍可阅读。

**想用光猫的排版**　内置 [42 个小说来源](docs/小说来源核验.md)，包括中文古典小说、近现代作品、独立作者自刊及多语书目。书目筛选和向原站检索的范围不同。按版本分别保存进度、书签和笔记。先试读，再决定是否入架。只有标注可离线的来源才能保存章节。

**已经在平台追书**　从「发现 → 官方平台」或「来源中心」选择网站。146 个小说入口和 90 个漫画入口分别在内嵌标签或系统浏览器中打开。登录、书架、付费以及阅读进度仍由原站管理。官网入口不计入光猫可直读来源。

[内置来源速查](docs/内置来源速查.md) · [官网入口](docs/官网入口.md) · [网络阅读和规则示例](docs/网络阅读.md) · [账号、联网与隐私](docs/数据与隐私.md)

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

「发现 → 发现漫画」支持 [32 个直读和 11 个纯整卷来源](docs/漫画来源核验.md)，另可从官方平台进入原站。可从崩坏3 官方漫画、創意漫畫大亂鬥、简繁中文译站、中文历史漫画、日文馆藏和连载中找作品。要收整卷，先核对授权和文件大小，下载后预览页序再入架。[查看可用来源和下载格式](docs/网络阅读.md#漫画从哪里找)

![整卷下载专区，列出格式、原站和可选卷册](docs/assets/comic-volumes.png)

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

在「设置 → 数据与备份」[创建备份](docs/assets/backup.png)。备份包含托管文件、已下载的小说章节和离线漫画页。引用原位置的漫画需要另存原件，或在创建时勾选一并备份。恢复前可以核对文件数量和离线页数。

[数据与隐私](docs/数据与隐私.md) · [迁移与恢复](docs/迁移与恢复.md)

## 下载与安装

下列步骤针对已发布版。请勿用体验文件覆盖现有安装。

1. 打开 [v0.2.4 发布页](https://github.com/whywuhaoyu/GlowCatReader/releases/tag/v0.2.4)，选择 [Windows x64 安装程序](https://github.com/whywuhaoyu/GlowCatReader/releases/download/v0.2.4/GlowCatReader-v0.2.4-windows-x64-setup.exe) 或 [Windows x64 便携包](https://github.com/whywuhaoyu/GlowCatReader/releases/download/v0.2.4/GlowCatReader-v0.2.4-windows-x64.zip) 和同版本的 [SHA-256 校验文件](https://github.com/whywuhaoyu/GlowCatReader/releases/download/v0.2.4/GlowCatReader-v0.2.4-SHA256SUMS.txt)。
2. 在 PowerShell 中执行下方命令，与校验文件中同名文件的 SHA-256 比对。使用便携包时改用 ZIP 文件名。
3. 运行安装程序后从开始菜单打开「光猫阅读」。使用便携包时，把压缩包完整解压到新目录，保留 `backend` 和 `third-party`。启动 `GlowCatReader.exe`，程序会自动启动本机服务。

```powershell
Get-FileHash .\GlowCatReader-v0.2.4-windows-x64-setup.exe -Algorithm SHA256
```

需要 Windows x64 和 Microsoft Edge WebView2 Runtime。发布包无需另装 Python、Node.js 或 Rust。当前 Windows 包未签名。升级前请在「设置 → 数据与备份」创建备份，另存引用原位置的漫画或勾选包含原件，然后正常退出旧版。

安装程序会从开始菜单或任务栏的「光猫阅读」快捷方式识别原目录，原位更新会保留 `inkdesk.env`。找不到原快捷方式时请自行核对安装目录。便携包请解压到新目录，并在首次打开前复制原有 `inkdesk.env`。详见[升级说明](docs/releases/v0.2.4.md)。

新库默认不启用网络来源、追更和模型。示例书库可按[构建说明](BUILD.md)在单独目录生成。

## 从源码构建

使用 PowerShell 7、Python 3.12 x64、Node.js 22 和 Rust MSVC 工具链。

```powershell
git clone https://github.com/whywuhaoyu/GlowCatReader.git
Set-Location GlowCatReader
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
pwsh -NoProfile -File scripts/build.ps1 -Python .\.venv\Scripts\python.exe
```

最后一行的 `PACKAGE=` 给出便携目录。[构建说明](BUILD.md) 还介绍如何生成演示数据、运行测试和复核发行包。

## 参与贡献

可通过 [Issues](https://github.com/whywuhaoyu/GlowCatReader/issues) 提交问题和改进建议。提交代码前请阅读[贡献指南](CONTRIBUTING.md)和[架构说明](docs/架构说明.md)。涉及隐私或安全的问题请按[安全说明](SECURITY.md)处理。

## 开源许可

原创代码和随附的原创示例采用 [MIT](LICENSE)。项目保留来自 StudyDesk 的版权声明。依赖及素材各有授权，详见[第三方许可和来源](docs/third-party/README.md)。请勿把个人备份、授权内容或凭据提交到仓库。
