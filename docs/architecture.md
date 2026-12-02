# 架构与数据

## 代码入口

| 路径 | 职责 |
| --- | --- |
| [`Start.cmd`](../Start.cmd)、[`app.py`](../app.py) | 启动工作台，提供本机 HTTP 服务、前端资源、项目 API 和 CSV 导出 |
| [`lqa/capture.py`](../lqa/capture.py)、[`lqa/hotkeys.py`](../lqa/hotkeys.py)、[`lqa/preview.py`](../lqa/preview.py) | ShareX 配置与运行、快捷键注册和预览点击交接 |
| [`lqa/store.py`](../lqa/store.py) | 项目与截图归档、收件箱恢复、标注版本和分析队列 |
| [`lqa/agent.py`](../lqa/agent.py)、[`lqa/models.py`](../lqa/models.py)、[`resources/`](../resources/) | 读取本机 Codex 提供方和模型目录，调用 CLI 按报告 schema 返回截图分析 |
| [`lqa/gateway.py`](../lqa/gateway.py)、[`lqa/codex_runtime.py`](../lqa/codex_runtime.py) | 拉取自定义网关模型、使用 DPAPI 保存 Key、按需安装固定版本的官方 Codex CLI |
| [`lqa/excel.py`](../lqa/excel.py)、[`lqa/strings.py`](../lqa/strings.py) | Excel 行索引、语言包检索以及问题与词条的核实关联 |
| [`frontend/src/`](../frontend/src/) | 工作台界面、项目设置、截图编辑器以及问题与相关条目视图 |

## 截图与分析流程

1. 同一个 Windows 会话中，工作台通过独立的 Windows 作业对象管理一个便携 ShareX 进程。截图和切换项目都复用该进程，更新截屏设置时等旧进程退出后再启动。工作台退出时由 Windows 清理此进程。ShareX 将截图交给本机工作台，收件箱扫描会恢复待归档文件。截图根据拍摄时间绑定当时选中的项目，同一张 ShareX 截图的重复回调共用原归档。
2. 原图和 `capture.json` 写入项目归档，截图进入待分析队列。预览结束、编辑器会话释放后，队列才会领取当前截图版本。标注修改会更新版本并重新排队。
3. 领取任务时将工作台选择的提供方、模型和推理强度写进当次截图记录。Codex CLI 在临时目录中读取截图、项目要求和参考文本，按 [`report.schema.json`](../resources/report.schema.json) 返回报告。显式选择的提供方和模型通过 CLI 参数传递，选择跟随默认值时由 CLI 读取本机配置。结果写回当前分析版本。手动停止会结束对应的 Codex 进程并释放队列。随工作台退出而中断的分析会在下次启动时重新排队。
4. 问题保存在截图归档中。词条视图对照项目语言包核实关联，按 Key 和中文原文汇总同一条目的问题与来源行。

旧版 CLI 拒绝目录中的 `max` 或 `ultra` 时，工作台根据错误中列出的级别生成临时兼容目录。所选推理强度受支持时，以原模型、提供方和强度重试该次分析。临时副本随调用结束清理。

自定义网关优先调用本机 Codex，再使用 `.lqa/cache/codex/` 中的固定版本运行时。首次测试通过后，工作台在 `library.json` 中保存 Base URL、模型、强度和 DPAPI 加密后的 Key。每次调用有独立的临时 Codex 配置，Key 通过进程环境交给网关。工作台从 CLI 事件读取当前进度，在截图记录保存模型设置和耗时。

## 本地数据

工作台默认使用应用目录下的 `.lqa/`。`library.json` 保存项目列表、当前项目和工作台设置，`inbox/` 保存 ShareX 的待归档文件。默认项目位于 `.lqa/projects/`，也可在创建时指定绝对路径。

每个项目归档目录包含两个同级文件夹。

- `captures/<截图编号>/` 保存原图、编辑后的图片和 `capture.json`。记录包括标签、备注、裁剪范围、标注坐标和分析结果。保存裁剪后，缩略图、该版本的 Codex 分析和 CSV 截图路径都采用裁剪结果，原图可用于重新编辑。
- `references/` 保存项目参考文件。导入 Excel 时同时保留原始工作簿和供 Codex 检索的 TSV 索引。索引包含各工作表的非空数据行、工作表名和 Excel 原始行号。公式读取工作簿中已保存的计算结果。

ShareX 截图保留 PNG，超过传输阈值时可用 JPG。工作台接受这两种 ShareX 格式，并用 imagesize 读取 JPG 尺寸。

[返回文档索引](README.md)
