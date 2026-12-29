<div align="center">

<img src="desktop/loading/icon.svg" width="64" alt="" />

# 光猫阅读 GlowCat&nbsp;Reader

**在 Windows 上读书、追漫画，也写自己的故事。**

[![Windows CI](https://github.com/whywuhaoyu/GlowCatReader/actions/workflows/ci.yml/badge.svg)](https://github.com/whywuhaoyu/GlowCatReader/actions/workflows/ci.yml)
[![正式版 v0.2.8](https://img.shields.io/badge/Release-v0.2.8-246354?style=flat-square)](https://github.com/whywuhaoyu/GlowCatReader/releases/tag/v0.2.8)
[![Windows x64](https://img.shields.io/badge/Windows-x64-396794?style=flat-square)](#安装与升级)
[![MIT 许可](https://img.shields.io/badge/License-MIT-815f36?style=flat-square)](LICENSE)

**[下载安装版](https://github.com/whywuhaoyu/GlowCatReader/releases/download/v0.2.8/GlowCatReader-v0.2.8-windows-x64-setup.exe)**　·　**[下载便携版](https://github.com/whywuhaoyu/GlowCatReader/releases/download/v0.2.8/GlowCatReader-v0.2.8-windows-x64.zip)**　·　[安装与升级](#安装与升级)

[使用指南](docs/使用说明.md) · [来源速查](docs/内置来源速查.md) · [全部文档](docs/README.md) · [新版变化](docs/releases/v0.2.8.md)

![光猫阅读最近页，继续读《雾港来信》第七章，回看最近读过的书和漫画](docs/assets/v024/recent.png)

</div>

昨天读到《雾港来信》第七章，今天打开「最近」，点「继续阅读」就能回到那一段。漫画会记住看到的那一话和图页，写到一半的作品也能从上次的章节继续。

**第一次打开是空书库。** 本地阅读和手工写作无需账号或模型。上图使用项目自带的演示数据，你的书、笔记和文稿保存在本机。

还没想好读什么时，可以在「最近」切换主书，或[先盲读一页](docs/使用说明.md#在最近页换书盲读)。阅读小说文字时，按 **F8** 打开阅读尺，按 **Shift + F8** 固定高度。

## 从电脑和手机收书

- **在电脑上**　把文件从资源管理器拖到「最近」或「书架」。图书与漫画压缩包可以一起拖，导入后能分别查看新书和漫画。原文件保留。
- **从手机传来**　两台设备连上同一个可信局域网，在光猫点「手机传书 → 开启接收」。用手机相机扫码，浏览器选文件即可。不需要中转软件。传输使用局域网明文 HTTP，传完请停止接收。[格式、限额与连接排查](docs/使用说明.md#从手机传书)
- **按兴趣找书**　在「发现小说」和「发现漫画」分别选择题材。点「兴趣偏好」可增删喜欢的词，或减少不感兴趣的内容。官网入口与应用内搜索结果分开呈现。[兴趣和翻页](docs/网络阅读.md#先按兴趣逛再搜书名)

## 第一次用光猫

- **导入自己的书**　把 TXT、EPUB、PDF 拖进「书架」。CBZ 和漫画 ZIP 也能一起拖入。图片目录和漫画 PDF 从「漫画」导入。[支持的格式](docs/漫画格式.md#本地文件)
- **试读小说**　在「来源中心」搜「简思阅」，点名称，选择「启用来源 → 浏览作品」。搜「四大名著」，打开《三国演义》。
- **找一部漫画**　启用「食品有意思 · 原创科普漫画」，在「发现漫画」搜《看清食品谣言》，先试读一话。[漫画来源](docs/内置来源速查.md#按话漫画)
- **回到原站书架**　在「发现」选小说或漫画，再点「官方平台」，用原账号继续读。[查找官网](docs/官网入口.md)
- **写第一章**　在「写作 → 新建作品」填标题，新建章节就能写。人物和大纲可以稍后补。[保存和找回旧稿](docs/作品历史.md)

## 先选来源，再找作品

在「来源中心」看一个来源支持什么，在「发现」里搜书、比较版本或试读。可以按语言、题材和离线能力筛选，只启用自己会用的几个。

| 来源中心 · 已启用的来源 | 发现 · 在选定范围内找书 |
| :---: | :---: |
| [![已启用的六个小说和漫画来源](docs/assets/v024/sources.png)](docs/assets/v024/sources.png) | [![古典小说与散文组合下的书目、筛选和分页](docs/assets/v024/discover.png)](docs/assets/v024/discover.png) |

### 书名能搜到，能不能直接读或离线看？

v0.2.8 有 **85 个作品来源**，另列 **236 个官网入口**。点来源名称可看到检索范围、阅读方式和离线条件。

| 类型 | 怎么找 | 在哪里读 | 离线能力 |
| --- | --- | --- | --- |
| [42 个小说来源](docs/内置来源速查.md#小说) | 1 个站内检索，28 个目录筛选，13 个固定书目 | 光猫小说阅读器 | 22 个支持分章保存 |
| [32 个按话漫画来源](docs/内置来源速查.md#按话漫画) | 1 个站内检索，14 个目录筛选，17 个固定书目 | 光猫漫画阅读器 | 18 个支持分话保存 |
| [11 个纯整卷来源](docs/内置来源速查.md#完整文件) | 选作品、版本和卷册 | 下载并确认入架后阅读 | 保存整卷文件 |
| [146 个小说官网、90 个漫画官网](docs/官网入口.md) | 使用原站的搜索和账号 | 内嵌标签或系统浏览器 | 依平台规则，光猫不提取正文或图页 |

内置直读来源中，**LiberShelf** 和 **islieb** 可以向原站提交关键词。其他来源在取得的目录或固定选集内匹配。维基共享资源既能按话读，也能整卷下载，表里只计入按话漫画一次。可用性和授权可能变化，详见[小说核验记录](docs/小说来源核验.md)和[漫画核验记录](docs/漫画来源核验.md)。

### 给通勤和周末各留一组来源

在「我的组合」建一组「古典小说与散文」作为小说默认，再建一组「漫画小馆」给漫画。常用来源可以同时加入「通勤书单」。发现页临时换组不会改掉默认设置，重叠的成员在同一次查询中只查一次。

[![三个组合分别显示成员、可查来源和默认范围](docs/assets/v024/groups.png)](docs/使用说明.md#让小说和漫画使用不同的来源)

- **逛书和试读**　切换五种陈列，翻页、筛选、比较同书版本。返回时保留本次浏览位置，某个来源超时可以单独重试。
- **追更和离线**　追更检查新章节，下载另行管理。出门前在「下载管理」核对完成状态，打开「仅本地阅读」试读。整卷下载后还需[确认入架](docs/网络阅读.md#整卷下载)。
- **使用自己的来源**　可[预览并导入静态规则](docs/网络阅读.md#导入示例)、[订阅公开规则](docs/网络阅读.md#订阅规则)，或连接自己的 [OPDS、WebDAV 书库](docs/漫画格式.md#连接私人书库)。采用订阅更新前可以先看差异。

## 让书架看起来像自己的

在「书架」或「漫画」顶部点[书房](docs/使用说明.md#仿真书架)，可以选海岸人文书房、经典私人藏书馆或现代独立艺术书店。点选七间书房中的任意一间，自动搭配布局、陈列与配色，也可逐项微调。打开「全局跟随书房配色」可让「最近」等页面一起换色。小说和漫画可以共用搭配，也可以分开设置。方向键选书，空格抽出，回车开读。按 **Ctrl + F** 在当前架上查找。

记得封面就用宫格或纯封面，核对长书名、作者和进度时切到列表或表格。同一本书可以加入多个分组。按 **Ctrl + K** 搜索藏书，也可从书架找回书签、摘录和笔记。

| 平面书架示例（v0.2.4） | 经典装帧示例（v0.2.4） |
| :---: | :---: |
| [![同一书架里的十二本虚构图书与各自进度](docs/assets/v024/shelf.png)](docs/assets/v024/shelf.png) | [![为雾港来信挑选装帧系列和颜色](docs/assets/v024/workshop.png)](docs/assets/v024/workshop.png) |

缺少封面时，光猫会用书名、作者和卷号排出书封。八类装帧保留了原有的 30 个经典系列。可以[比较候选封面](docs/使用说明.md#调整无封面书籍)、展开书衣、预览上架效果，再决定是否保存。批量换装会保留图片、单独选款和锁定的封面。

## 从读到写

| 小说与 PDF | 漫画 |
| :---: | :---: |
| [![雾港来信的第七章灯塔，带目录、搜索、书签和排版工具](docs/assets/v024/reading.png)](docs/assets/v024/reading.png) | [![示例漫画归岸中的黑白灯塔和海浪](docs/assets/v024/comic.png)](docs/assets/v024/comic.png) |

**读书**　文字书支持连续滚动和翻页，字体、行距和版心可按书调整。用书签记住位置，选中文字做摘录，再从「摘录与笔记」把本书全部已保存的摘录导出为 Markdown。PDF 可查找文字、缩放、反色和按页定位。[阅读与排版](docs/使用说明.md#读一本书)

**看漫画**　单页、双页、连续和长条布局适合不同画面。放大看细节，按 Ctrl + G 跳页。原站换图、撤下章节时，可以核对旧书签和已有的离线副本。[漫画续读](docs/使用说明.md#找到上次读到的那一话)

**写作**　建一章，写正文，按 Ctrl + S 保存。找回旧稿时先预览，放进编辑器核对后再保存。导出 TXT 或 Markdown 只取已保存的正文。可选的[写作助手](docs/写作助手.md)把建议留在候选区。

[![写作编辑器，左侧是章节目录，右侧继续写第三章《归途》](docs/assets/v024/editor.png)](docs/作品历史.md)

## 安装与升级

需要 **Windows x64** 和 Microsoft Edge WebView2 Runtime。发行包已包含本机服务，无需另装 Python、Node.js 或 Rust。

| 选择 | 首次使用 | 升级 |
| --- | --- | --- |
| [安装版 EXE](https://github.com/whywuhaoyu/GlowCatReader/releases/download/v0.2.8/GlowCatReader-v0.2.8-windows-x64-setup.exe) | 运行安装程序，从开始菜单打开「光猫阅读」 | 先备份并退出旧版。核对原安装目录，原位更新会保留 `inkdesk.env` |
| [便携版 ZIP](https://github.com/whywuhaoyu/GlowCatReader/releases/download/v0.2.8/GlowCatReader-v0.2.8-windows-x64.zip) | 完整解压，保留 `backend` 和 `third-party`，运行 `GlowCatReader.exe` | 解压到新目录。使用自定义数据路径时，首次启动前复制原有 `inkdesk.env` |

**升级前**，在「设置 → 数据与备份」创建备份。引用原位置的漫画请另存原件，或勾选「备份中也包含引用原位置的漫画」。安装包和便携包默认都使用本机书库，避免同时打开同一份数据。

<details>
<summary>核对下载文件和版本</summary>

当前 Windows 包未签名。从 [v0.2.8 发布页](https://github.com/whywuhaoyu/GlowCatReader/releases/tag/v0.2.8) 下载程序和 [SHA256SUMS.txt](https://github.com/whywuhaoyu/GlowCatReader/releases/download/v0.2.8/GlowCatReader-v0.2.8-SHA256SUMS.txt)。在下载目录打开 PowerShell，运行与你下载的文件对应的一行，对照校验文件中同名文件的 SHA-256。

```powershell
Get-FileHash .\GlowCatReader-v0.2.8-windows-x64-setup.exe -Algorithm SHA256
Get-FileHash .\GlowCatReader-v0.2.8-windows-x64.zip -Algorithm SHA256
```

启动后在「设置 → 关于光猫阅读」查看版本号。逐个安装文件的摘要见[发行清单](https://github.com/whywuhaoyu/GlowCatReader/releases/download/v0.2.8/GlowCatReader-v0.2.8-manifest.json)。

</details>

### 书库与隐私

- **数据位置**　默认保存在 `%LOCALAPPDATA%\InkDesk`。光猫阅读原名 InkDesk，沿用原数据目录。实际位置以「设置 → 数据与备份 → 打开数据目录」为准。
- **联网范围**　新库默认不开启直读来源、定时追更和模型。打开官网、检测来源或查询作品会连接相应站点。仅本地阅读会暂停来源请求，助手单独控制。[数据与隐私](docs/数据与隐私.md)
- **换机恢复**　先核对备份预览。恢复会切换整套书库，无法合并后续进度和新稿件。请先保留目标库中已有的修改。[离线备份](docs/离线备份.md) · [迁移与恢复](docs/迁移与恢复.md)

## 构建与贡献

桌面窗口使用 Tauri 和 Rust，界面使用 Vue 与 TypeScript，本机服务使用 Python、FastAPI 和 SQLite。可从[构建说明](BUILD.md)开始，用仓库自带的示例库运行。另见[架构说明](docs/架构说明.md)、[贡献指南](CONTRIBUTING.md)与[更新记录](CHANGELOG.md)。

欢迎通过 [Issues](https://github.com/whywuhaoyu/GlowCatReader/issues) 提交可复现的问题。请用示例数据，勿上传私人书库、账号、原始日志或备份。安全问题请按[安全说明](SECURITY.md)反馈。

原创代码及随附的原创示例采用 [MIT](LICENSE) 许可，保留来自 StudyDesk 的版权声明。依赖、字体和演示素材见[第三方声明](docs/third-party/README.md)。
