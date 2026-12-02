<h1 align="center">LQA Helper</h1>

<p align="center"><strong>把游戏里的本地化问题整理成可追溯的修订清单。</strong></p>

<p align="center">面向本地化测试团队的 Windows 工作台。快捷键截下现场，标注问题位置，<br>让 Codex 在后台对照术语表和项目要求整理问题。</p>

<p align="center">
  <a href="#快速开始"><strong>快速开始</strong></a> ·
  <a href="https://github.com/dorajackcui/lqaHelper/archive/refs/heads/main.zip">下载源码 ZIP</a> ·
  <a href="docs/usage.md">使用手册</a>
</p>

## 从测试现场到修改清单

### 1. 用户截图并标注

按 <kbd>F8</kbd> 截取当前窗口，或按 <kbd>F9</kbd> 框选区域。点右上角缩略图打开编辑器，可画红框、加箭头、裁剪，并记录标签和备注。

![LQA Helper 截图编辑器。测试者在合成法语结算页圈出继续按钮，添加标签和备注。](docs/assets/workbench.png)

### 2. Codex 在后台整理问题

保存标注后，测试者可以继续测试。Codex 根据同一张截图、标注和项目参考文本，把发现的问题、修改建议和可核实的词条整理到 **待处理问题**。

![LQA Helper 待处理问题列表。Codex 发现继续按钮的法语被截断、返回菜单按钮仍是英文，并给出修改建议和参考词条。](docs/assets/workbench-issues.png)

从问题卡片可以回看截图并标为已处理。切到 **相关条目** 可按语言包的 Key 和中文原文查看关联截图与来源行。两种视图都可以导出 CSV。

## 快速开始

1. **启动工作台。** 将 Windows x64 便携包 `LQA-Helper-Windows-x64.zip` 完整解压到可写目录，双击 `Start.cmd`。也可以下载源码 ZIP，解压后运行同一脚本，首次启动需要联网准备组件。
2. **新建项目。** 填写项目名称，按需选择归档目录、拖入参考文本，并填写目标语言和检查重点。
3. **开始测试。** 回到游戏窗口按快捷键截图，点击右上角缩略图添加标注。需要后台分析时，在 **Codex 设置** 里连接自定义网关或本机 Codex。

便携版可离线截图、标注和导入 Excel。文件按项目保存在本机。启用后台分析后，Codex 会读取相关截图、标注和项目参考文本。

[查看安装、操作和故障排查](docs/usage.md) · [开发文档](docs/README.md)
