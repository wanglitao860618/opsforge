# 变更记录（CHANGELOG）

本文件遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/) 约定，版本号遵循 [Semantic Versioning](https://semver.org/lang/zh-CN/)。

## [Unreleased]

## [0.3.0] - 2026-12-17

### Added

- **README 首屏演示动图** `assets/demo.gif`（1000×560，68 帧）：`ops inspect` 采集 web01/db01 → 健康分收敛到 45 → 等级「异常」→ 6 项异常逐条呈现；由 `scripts/make_demo_gif.py` 从 `docs/examples/inspect_report.example.json` 的真实样例渲染，可重复生成。
- **发布物料包** `docs/LAUNCH_KIT.md`：Show HN / Reddit / V2EX 文案、awesome-lists 投递条目与 PR 目标、PyPI 发布步骤与 7 天发布检查表。
- 控制台巡检报告新增「巡检主机」区块（每台主机的可达状态与目标地址）。

### Changed

- **前端静态资源迁入包内** `opsforge/console/web/`（原 `console/web/`）：v0.2.0 的 wheel 只有 57 个文件、不含 `index.html/app.js/style.css`，`pip install opsforge` 后控制台无页面；迁移后 `package-data` 生效，wheel/sdist 与仓库内运行都能正确加载 UI。
- 新增 `Python :: 3.13` 分类器（CI 已覆盖 3.13）。
- 控制台「执行巡检」数据流改为两步：先 `POST /api/run` 执行 `ops inspect --json`，再把 `data` 作为 `results` 交给 `POST /api/analyze` 评分；接口契约不变（run 返回 envelope、analyze 返回 HealthReport）。

### Fixed

- **T-8 控制台巡检数据流**：此前 `/api/analyze` 未携带 results，健康分恒为 100、`host_count=0`；现在分数由真实巡检结果驱动（失败时提示检查 `SSH_HOSTS`）。
- **CI Python 3.9 矩阵失败**：`ubuntu-latest` 已切换到 Ubuntu 26.04，`actions/setup-python` 无 3.9 预编译包（`The version '3.9' ... was not found for Ubuntu 26.04`）。CI 固定 `runs-on: ubuntu-22.04`，新增 3.13 矩阵项并关闭 `fail-fast`（单个版本失败不再取消其它版本）；内联「结构依赖校验」脚本去掉 `int | None` 注解以兼容 3.9 语法。

## [0.2.0] - 2026-12-16

### Added

- **`service_ops` 对外代运维 CLI**：`clients`（多客户档案）/ `inspect`（客户巡检评分）/ `report`（品牌化 HTML 报告）/ `notify`（告警通道演练与测试）/ `schedule`（单轮或常驻定时巡检）。
- **多客户档案**（`core/clients.py`）：客户名 → 独立 `.env` 路径登记到 `~/.opsforge/clients.json`（`OPS_CLIENTS_PATH` 可覆盖），档案不保存任何凭据。
- **告警通知**（`core/notify.py`）：企业微信 / 钉钉 / 飞书 / 通用 Webhook 四通道，纯 urllib 零依赖；健康分低于 `OPS_ALERT_MIN_SCORE`（默认 70）或出现高危项触发；webhook 地址纳入脱敏范围；手动外发需 `--force`。
- **巡检报告**（`core/report.py`）：单文件 HTML，含健康分、等级、异常项与处置建议、脱敏主机清单，可打印为 PDF；所有字段经 HTML 转义与 `redact()`。
- **周期调度器**（`core/scheduler.py`）：固定间隔循环执行客户巡检，单轮失败不中断，记录每轮结果。
- **Web 控制台「客户管理」页**：登记 / 移除客户，一键巡检、生成报告；新增 `GET/POST /api/clients` 与 `POST /api/clients/delete`。
- **Windows 中文请求体兼容**：控制台解析 JSON 请求体时 UTF-8 优先、GBK 兜底，修复中文 Windows 终端 curl 发送中文客户名乱码。
- `.env.example` 增加 `OPS_WEBHOOK_*` 与 `OPS_ALERT_MIN_SCORE` 配置段。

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

[Unreleased]: https://github.com/wanglitao860618/opsforge/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/wanglitao860618/opsforge/releases/tag/v0.3.0
[0.2.0]: https://github.com/wanglitao860618/opsforge/releases/tag/v0.2.0
[0.1.0]: https://github.com/wanglitao860618/opsforge/releases/tag/v0.1.0
