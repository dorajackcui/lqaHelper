# 开发与验收

## 本地启动

在 Windows 源码目录双击 **Start.cmd**。启动脚本先准备 ShareX，再优先使用便携版自带的 Python，随后尝试本机 Python 3.10 或更高版本。缺少合适的 Python 时，脚本会下载并校验官方嵌入式运行时。分发和启动依赖见 [第三方组件](dependencies.md)。

使用已安装的 Python 启动独立测试实例时，可以指定其他数据目录和端口，也可以关闭 ShareX 和自动打开浏览器。应用默认监听 `127.0.0.1:47628`。

```powershell
python app.py --data .runtime/lqa-dev --port 47629 --no-sharex --no-browser
```

## 前端构建

源码位于 [`frontend/src/`](../frontend/src/)，运行时由 Python 服务提供 [`web/`](../web/) 下的编译产物。首次安装依赖或锁文件变化时，在源码根目录运行以下命令。

```powershell
Set-Location frontend
npm ci
npm run build
```

`npm run build` 更新 `web/app.js`、`web/style.css`、Inter 字体和第三方许可声明。提交前端改动时同步提交对应的生成文件。

前端面向桌面大屏，以 **1440 px** 和 **1920 px** 宽度验收。项目栏常驻左侧，截图编辑器使用横向工具栏。通用控件优先从 shadcn/ui 引入，交互使用 Radix UI，图标使用 Lucide。主题颜色、字体和间距集中在 [`frontend/src/theme.css`](../frontend/src/theme.css)。

## 测试

在源码根目录运行：

```powershell
python -m unittest discover -s tests -v
```

有嵌入式 Python 的便携目录也可运行：

```powershell
.\vendor\python\python.exe -m unittest discover -s tests -v
```

测试使用临时项目，覆盖截图队列与归档、项目归属、参考文件导入、词条关联、预览和快捷键。合成工作簿和图片样本位于 [`tests/fixtures/`](../tests/fixtures/)。

## 仓库与便携包

[`.gitignore`](../.gitignore) 通过允许列表限定可提交的顶层文件和目录。真实截图、项目参考表、导出 CSV、ShareX 本机设置和便携 ZIP 默认留在本地。README 使用的合成演示图存放在 `docs/assets/`。

更新 Windows x64 便携包时，将运行时、编译产物和第三方许可证随包提供。若包内分发产品 README，一并带上它链接的 `docs/` 和 `AGENTS.md`，并从新解压的目录确认图片、文档链接和 `Start.cmd` 均可使用。

[返回文档索引](README.md)
