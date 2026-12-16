# 变更记录（CHANGELOG）

本文件遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/) 约定，版本号遵循 [Semantic Versioning](https://semver.org/lang/zh-CN/)。

## [Unreleased]

## [0.1.0] - 2026-12-15

### Added

- **四大 CLI 能力域**：`ops`（SSH 系统运维）、`db_ops`（MySQL/PostgreSQL/Redis）、`devops_ops`（Docker/K8s/Nginx/cron/发布回滚/编排）、`cicd_ops`（Jenkins/GitLab），统一 8 个公共参数与语义化退出码。
- **统一 JSON envelope**（`schema: opsforge/1`）：`ok / exit_code / data / error / meta`，AI / Agent / 流水线可直接消费。
- **巡检评分**：`core.scoring.analyze()` 纯函数，磁盘/内存/负载/连通/容器多维度 0-100 评分 + 等级 + 逐条处置建议。
- **凭据安全内建**：`redact()` 覆盖全部敏感键与 HTTP 头；JSONL 审计脱敏落盘；配置视图不回显明文。
- **危险操作双保险**：CLI `--force` 门控 + Web 控制台二次确认（HTTP 409）。
- **本地 Web 控制台**：原生 HTML/JS/CSS 零构建，概览/运维/巡检/审计/配置五页，仅绑定 `127.0.0.1`。
- **插件化注册表**：`DbAdapter` / `CICDAdapter` / `Inspector` 三个 Protocol 扩展点，「加文件 + 注册」即可扩展。
- **工程化**：`pyproject.toml` 打包 + `console_scripts`、`pytest` 单测、`ruff` 规范、GitHub Actions CI/Release、一键启动脚本。

### Notes

- 由成熟蓝本 `linux-ssh-ops` 工程化演进而来，命令语义与参数名保持兼容，零学习成本迁移。

[Unreleased]: https://github.com/wanglitao860618/opsforge/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/wanglitao860618/opsforge/releases/tag/v0.1.0
