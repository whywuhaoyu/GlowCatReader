# 第三方许可与演示素材

本项目的原创代码使用 [MIT 许可](../../LICENSE)。迁入的 StudyDesk 代码保留原版权声明。下列组件、字体及其数据文件各自遵守原始许可。发行包内的同一目录名为 `third-party`，主许可在程序旁的 `LICENSE`。

| 清单 | 如何核查 |
| --- | --- |
| [Frontend.txt](Frontend.txt) | 对照 `frontend/package-lock.json` 中的生产依赖。含 Vue、Vite 生成的应用所用组件、Lucide 图标、Markdown 编辑与 PDF 阅读依赖 |
| [Python.txt](Python.txt) | 对照 `requirements-lock.txt` 与 Windows x64 软件包。含 Python 解释器、FastAPI、Uvicorn、Pillow、PDFium 和打包组件 |
| [Rust.txt](Rust.txt) | 对照 `desktop/Cargo.lock` 及 Windows 目标平台的依赖树。含 Tauri、WebView2 绑定和桌面插件 |

清单列有上游地址、版本、适用条款和版权原文。部分构建、平台和可选组件只用于生成软件或其他运行环境。相同的许可文本按适用组件合并列出。开发回归检查使用 [Playwright Core](https://github.com/microsoft/playwright/blob/main/LICENSE)（Apache-2.0），不随桌面软件分发。

## 字体、图标和媒体

- 界面中文和西文通过系统字体栈显示，不重新分发 Windows 系统字体。文档阅读器采用 PDF.js 自带的标准字体、字符映射和图像解码组件，原始声明见前端清单。
- 线性界面图标取自 [Lucide](https://lucide.dev/license)。Windows WebView2 Runtime 由本机提供，未打入压缩包。
- 「光猫阅读」应用图标由本项目绘制。概念草图使用 OpenAI 图像生成工具，定稿为手工编写的 SVG 路径，不依赖外部字体。矢量源文件位于 `desktop/loading/icon.svg`，PNG 和多尺寸 ICO 位于 `desktop/icons/`。
- `scripts/demo.py` 中的短篇和写作样稿由项目提供，书封由 `frontend/src/components/Cover.vue` 绘制。任何与现实作品同名的情况均为巧合。
- `docs/assets/v024/` 中的配图由 Windows 上的 Edge 加载 v0.2.4 发行包内置界面和本机服务采集，使用 `scripts/demo.py` 创建的隔离示例库。来源组合由示例库手动配置，发现页展示内置来源的公开书目信息和光猫生成的封面。其余早期截图与动图来自桌面程序，动图通过 FFmpeg 缩放并编码。
- `examples/media/storm.png` 是为演示作品《归岸》生成的黑白灯塔漫画，使用 OpenAI 图像生成工具创作。图片可用于运行、修改和再分发此示例。未引用私人漫画或第三方角色。
- 书架样例由开发者显式生成，日常新建的书库为空。RAR 与 7Z 容器的读取依赖系统可用的归档组件，压缩包中不含独立的解压软件。
- 截图和动图来自本项目运行中的演示库。示例书架中的进度、人物和作品均为虚构，仅用于展示操作。设计参考图、第三方课程实录、出版物和个人档案均未随软件分发。

## 更新依赖时

1. 检查锁文件、实际安装的发行版文件及 Windows 目录的新增资源，留意字体、原生库和编解码器的许可。
2. 记录使用版本的来源地址和版权原文，更新上面的清单。若某项授权不明确，先将该项排除在分发范围之外。
3. 从干净检出重建并核对文件清单，检查三个声明文件与发行包内的副本是否一致。按 [构建说明](../../BUILD.md) 验证随包功能。

第三方课程网页、在线来源、模型与用户自行加入的资料由各自的权利人提供。加入本地库不会改变原有授权。
