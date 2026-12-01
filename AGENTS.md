# LQA Helper 仓库指南

LQA Helper 是 Windows 本地化测试工作台。面向用户的产品入口是 [README.md](README.md)，开发和维护资料从 [文档索引](docs/README.md) 进入。

## 开发入口

- [开发与验收](docs/development.md) 记录本地启动、前端构建、测试、便携打包和仓库文件管理。
- [架构与数据](docs/architecture.md) 记录模块职责、截图与分析流程、数据目录及 Excel 索引。
- [第三方组件](docs/dependencies.md) 记录固定版本、上游来源和许可证位置。
- [使用手册](docs/usage.md) 记录安装、界面操作、默认值和排查方式。

## 维护约定

- 前端源码在 `frontend/src/`。修改前端后从 `frontend/` 运行 `npm run build`，同步提交 `web/` 的生成产物。
- 截图、编辑器、分析队列或词条索引涉及版本和归属时，先查 [架构与数据](docs/architecture.md) 中的实现入口，再运行相关测试。
- 以 `.gitignore` 的白名单管理提交内容。文档截图和测试样本使用合成数据，实际项目归档、运行时状态和导出留在本机。
- 改动会影响用户操作、默认值、数据格式或依赖版本时，更新对应主题文档。产品 README 保留产品概览和快速上手。
