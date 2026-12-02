# 第三方组件

- **ShareX** 使用 17.1.0 官方便携二进制和 Windows 的 .NET Framework 4.8。随包保留截图和区域标注所用组件，省去 FFmpeg、录屏设备安装器和 ExifTool。[setup-sharex.ps1](../setup-sharex.ps1) 可从官方包校验 SHA-256 并重新提取。[正式发布](https://github.com/ShareX/ShareX/releases/tag/v17.1.0) · [对应源码](https://github.com/ShareX/ShareX/tree/v17.1.0)
- **GameLQA** 的 MIT 版本用作 LQA 类别、严重度、问题字段和检查清单的来源。[许可证](../resources/GameLQA-LICENSE.txt) · [对应源码](https://github.com/Grayson0130/GameLQA/tree/265e7492b291f2c7913acfcc0a89c39bbc5a7cf6)
- **Python** 便携版使用官方 CPython 3.14.10 Windows x64 嵌入式运行时。[安装脚本](../scripts/setup-python.ps1) · [Python 发布](https://www.python.org/downloads/release/python-31410/)
- **Codex CLI** 自定义网关优先调用本机安装的 CLI，再查找工作台运行时缓存。缺少运行时的电脑可在首次测试时自动下载并校验官方 0.172.0 Windows x64 运行时。[Codex 非交互模式](https://developers.openai.com/codex/noninteractive/) · [固定版本运行时及校验值](https://pypi.org/project/openai-codex-cli-bin/0.172.0/#files)
- **Tomli 2.4.1** 为使用系统 Python 3.10 的用户读取 Codex TOML 配置。Python 3.11 及以上使用标准库 `tomllib`。[许可证](../vendor/tomli/LICENSE) · [上游项目](https://github.com/hukkin/tomli)
- **前端** 使用 shadcn/ui、Radix UI 和 Lucide。便携包自带编译后的界面、Inter 字体和许可证。[shadcn/ui](https://ui.shadcn.com/docs/components) · [Radix UI](https://www.radix-ui.com/) · [Lucide](https://lucide.dev/) · [第三方许可声明](../web/ui/THIRD-PARTY-NOTICES.txt) · [Inter 许可证](../web/ui/Inter-LICENSE)
- **Excel 读取** 使用随包分发的 Python wheels，许可证包含在 [`vendor/excel/`](../vendor/excel/) 中的各个 wheel 内。[openpyxl 3.1.5](https://pypi.org/project/openpyxl/3.1.5/) · [et_xmlfile 2.0.0](https://pypi.org/project/et-xmlfile/2.0.0/) · [xlrd 2.0.2](https://pypi.org/project/xlrd/2.0.2/)
- **multipart** 用于分块读取参考文件上传。[许可证](../vendor/formdata/LICENSE) · [multipart 2.0.1](https://pypi.org/project/multipart/2.0.1/)
- **imagesize** 用于读取 JPG 截图尺寸。[许可证](../vendor/imagesize/LICENSE.rst) · [imagesize 1.4.1](https://pypi.org/project/imagesize/1.4.1/)

[返回文档索引](README.md)
