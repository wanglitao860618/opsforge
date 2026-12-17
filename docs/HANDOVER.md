# opsforge 运维交接文档（HANDOVER）

| 项目 | 内容 |
|---|---|
| 文档版本 | v1.0 |
| 交接日期 | 2026-12-16 |
| 交接物 | opsforge v0.3.0 本地运维工作站（代码 + 运行环境 + 演练目标 + 文档） |
| 项目根目录 | `C:/Users/Administrator/WorkBuddy/2026-12-15-12-05-14/opsforge/` |

> 本文档面向**接手本系统运维/开发工作的人**。面向最终用户的操作指引见 [`USER_MANUAL.md`](USER_MANUAL.md)。

---

## 1. 系统概览

opsforge 是零依赖、本地优先的自动化运维工具箱：4 个 CLI（SSH 系统运维 / 数据库 / DevOps / CI-CD）+ 本地 Web 控制台（巡检评分 0-100、审计日志），凭据天生不入代码。架构与扩展点见 [`ARCHITECTURE.md`](ARCHITECTURE.md)。

**当前交付状态**：

| 项 | 状态 |
|---|---|
| 功能开发 | ✅ 五成员全部交付，286 pytest 全绿，ruff clean（v0.1.0 四大 CLI + v0.2.0 代运维层 + v0.3.0 控制台巡检数据流与打包修复） |
| 上线验收 | ✅ 关千锤验收放行（0 阻断项） |
| 本地运行环境 | ✅ venv 就绪，paramiko 3.5.1 |
| SSH 闭环 | ✅ 本机 OpenSSH Server + 密钥免密登录已打通 |
| db_ops 实战 | ✅ 对本机 Redis 5.0.14 ping/health/size 全通（真实主机验证） |
| Web 控制台 | ✅ 六页面（含「客户管理」）+ API 全链路 200，仅监听 127.0.0.1:8765 |
| 代运维闭环（v0.2.0） | ✅ `service_ops` 多客户档案 / 巡检 / 品牌化报告 / 告警通知 / 定时调度（单测覆盖，未接真实 Webhook） |
| 商业化物料 | ✅ `../opsforge-sales/`（套餐定价、获客手册、接入路线图、样例报告）+ `../ops-delivery/`（软件清单 + 安装/联动/排障/入场执行文档） |
| GitHub 发布 | ✅ 已上线 https://github.com/wanglitao860618/opsforge ：`v0.2.0`、`v0.3.0` 均已发 Release（whl + tar.gz）、12 Topics、CI 3.9/3.11/3.12/3.13 全绿、README 首屏演示动图 |

## 2. 本地环境拓扑

```
opsforge（venv, opsforge/.venv）
   │
   ├─ SSH ──► 127.0.0.1:22   Windows OpenSSH Server（sshd，自启）
   │            认证：密钥 C:\Users\Administrator\.ssh\id_ed25519（无口令）
   │            授权文件：C:\ProgramData\ssh\administrators_authorized_keys
   │
   ├─ db_ops ──► 本机 Redis 5.0.14 服务（127.0.0.1:6379，无密码，经 SSH 执行 redis-cli）
   │             本机 MySQL80 服务（127.0.0.1:3306，凭据待配置，见 §6）
   │
   └─ cicd_ops ──► 本机 Jenkins（127.0.0.1:8080，认证开启，API Token 待配置，见 §6）
```

相关服务均为 Windows 服务（Automatic 自启）：`sshd`、`Redis`、`MySQL80`、`Jenkins`。

**配置文件**：项目根目录 `.env`（已被 .gitignore 排除，不入库）：

```ini
SSH_HOST=127.0.0.1
SSH_USER=Administrator
SSH_KEY_PATH=C:/Users/Administrator/.ssh/id_ed25519
SSH_STRICT_HOST_KEY=yes
DB_TYPE=redis
DB_HOST=127.0.0.1
DB_PORT=6379
OPS_CONSOLE_PORT=8765
```

## 3. 启动与验证（每天上班第一条命令）

```bash
cd C:/Users/Administrator/WorkBuddy/2026-12-15-12-05-14/opsforge

# 1) 环境自检（配置 + SSH 连通）
.venv/Scripts/python.exe -m opsforge.cli.ops config --json
.venv/Scripts/python.exe -m opsforge.cli.ops test --json

# 2) 数据库巡检
.venv/Scripts/python.exe -m opsforge.cli.db_ops ping --db-type redis --json

# 3) 启动 Web 控制台 → 浏览器打开 http://127.0.0.1:8765
.venv/Scripts/python.exe -m opsforge.console.server
# 或双击 start.bat

# 4) 全量测试（改动代码后必跑）
.venv/Scripts/python.exe -m pytest tests/ -q        # 期望 286 passed
.venv/Scripts/python.exe -m ruff check .             # 期望 All checks passed
```

**退出码约定**：0 全成功 / 1 执行失败 / 2 配置或参数错误 / 130 用户中断。所有 `--json` 输出统一 envelope（`schema: opsforge/1`），可被脚本/AI 直接消费。

## 4. 日常运维 SOP

| 场景 | 操作 |
|---|---|
| 例行巡检 | 控制台「巡检报告」一键执行；或 `ops inspect --json` + `core.scoring.analyze`。健康分 ≥90 健康 / 70-89 需关注 / <70 异常 |
| 异常处置 | 按 findings 的 `suggestion` 逐条处理；变更类操作（restart/stop/deploy 等）必须 `--force` 或 Web 二次确认 |
| 数据库巡检 | `db_ops ping → health → slowlog → size`，按需 `backup --force` |
| 故障排查 | `ops test` 连通性 → `ops exec "命令"` 精查 → `ops logs` → `devops_ops docker ps` |
| 审计追溯 | 控制台「审计日志」页；JSONL 落盘于 `OPS_AUDIT_PATH`（默认 `~/.opsforge/audit.jsonl`） |
| 批量操作 | 先 `--target 单台` 验证 → 再 `--hosts-file` 批量；多主机编排用 `playbook` |

**安全铁律**（违反即事故）：
1. 绝不把密码/Token 写进代码、日志、报告、对话；`.env` 与 `hosts.json` 永不入库。
2. 破坏性操作必须显式 `--force`；前端绝不自动注入。
3. 控制台只监听 `127.0.0.1`，不得改为 `0.0.0.0`。
4. 先 `test`/`inspect` 确认范围与水位，再执行变更；先单台后批量。

## 5. 代码与提交规范

- Git 仓库：项目根目录，`main` 分支，当前 8 个提交（v0.1.0 基线 + requirements 修复 + Redis 修复 + 文档 + v0.2.0 代运维层同步 + CI 修复 ×2（`cbf5058`、`80623bd`））；`origin` = GitHub 已推送，`local` = 本地裸仓库 `git-server/repos/opsforge.git`。
- 提交遵循 Conventional Commits（feat/fix/docs/test）。
- 依赖铁律：`cli/console → inspectors → core` 单向；core 不依赖上层；inspectors 互不依赖。CI 有结构检查。
- 扩展点：新增数据库 / CI 平台 / 能力域 = 「加适配器文件 + 注册表注册」，不动核心逻辑，见 [`CONTRIBUTING.md`](../CONTRIBUTING.md)。

## 6. 已知问题与待办清单

| 编号 | 事项 | 优先级 | 说明 |
|---|---|---|---|
| T-1 | ~~GitHub 仓库推送~~ ✅ 已完成（2026-12-17） | - | 仓库 https://github.com/wanglitao860618/opsforge 已建（Public），main 已推送，`v0.2.0` Release 已发布；凭据由 Git Credential Manager 浏览器授权并缓存，后续 `git push origin main` 可直接推 |
| T-2 | MySQL 凭据配置 | 中 | MySQL80 服务运行中但 root 密码未写入 `.env`。配置 `DB_TYPE=mysql` + `DB_PASSWORD` 后即可 `db_ops health --db-type mysql` 实战 |
| T-3 | Jenkins API Token | 中 | Jenkins 8080 已开认证。用户登录后「People → Administrator → Security → Add API Token」，配置 `JENKINS_URL/JENKINS_USER/JENKINS_TOKEN` 后 `cicd_ops jenkins jobs` 即可实战 |
| T-4 | Linux 巡检目标 | 中 | `ops inspect` 采集的是 Linux 命令（df/free/uptime），在 Windows 目标上不适用。接入 Linux 目标（VMware 虚拟机或云主机）后评分闭环才完整。D:\ruanjianbao 有 VMware Workstation 15 安装包与密钥，虚拟机 ISO 需自备 |
| T-5 | Redis 5.0 兼容回归 | 低 | redis 适配器已按单命令修复并真机验证；后续新增命令时注意 redis-cli 不支持分号多语句 |
| T-6 | README 动图 / PyPI / 双语 README | 低 | 涨星运营清单：Topics 与 Release 已完成（12 topics、v0.2.0 含 whl/tar.gz）；剩下 README 首屏动图、Show HN / awesome lists 投递、PyPI 发布 |
| T-7 | 告警通道真实联调 | 中 | `service_ops notify` 目前仅用本地 mock 验证；需在 `.env` 填入真实 `OPS_WEBHOOK_WECOM/DINGTALK/FEISHU` 地址后 `--dry-run` 再 `--force` 实测 |
| T-8 | ~~控制台巡检数据流~~ ✅ v0.3.0 已修 | - | 前端 `runAnalyze` 先 `POST /api/run`（`ops inspect --json`）再把 `data` 作为 `results` 交 `POST /api/analyze`；报告页新增「巡检主机」区块；回归测试 `test_analyze_with_real_inspect_results`（45 分 / 6 项 / host_count>0） |

## 7. GitHub 发布状态与日常推送（T-1 已完成）

**2026-12-17 已执行**（网络恢复后一次完成）：
- 用户在网页创建空仓库 `wanglitao860618/opsforge`（Public，未勾 README）→ `git push -u origin main` 成功（Git Credential Manager 弹「Connect to GitHub」窗口，浏览器 OAuth 授权，凭据已缓存到本机凭据管理器）
- `git tag -a v0.2.0` 并推送 → Release 工作流成功，发布 https://github.com/wanglitao860618/opsforge/releases/tag/v0.2.0 （资产 `opsforge-0.2.0-py3-none-any.whl` 116,875B、`opsforge-0.2.0.tar.gz` 104,247B）
- 仓库 Topics 已打 12 个：devops / ops / ssh / automation / python / cli / sre / monitoring / server-management / self-hosted / infrastructure / opsforge
- 首次 CI 失败原因：`ubuntu-latest` 已切 Ubuntu 26.04，`setup-python` 无 3.9 预编译包 → 已修：CI 固定 `runs-on: ubuntu-22.04`、矩阵加 3.13、`fail-fast: false`（`cbf5058`），随后 3.9 在「结构依赖校验」步骤报语法错（内联脚本用了 3.10+ 的 `int | None`）→ 去掉注解（`80623bd`）。最终 CI 3.9 / 3.11 / 3.12 / 3.13 四版本全绿

**日常推送**（凭据已缓存，无需再授权）：
```bash
cd C:/Users/Administrator/WorkBuddy/2026-12-15-12-05-14/opsforge
git push origin main           # → GitHub
git push local main            # → 本地裸仓库 git-server/repos/opsforge.git
git tag -a v0.x.y -m "说明" && git push origin v0.x.y   # 打新版（tag 必须等于 __version__）
```
若某天凭据失效：执行一次 `git push` 会自动弹「Connect to GitHub」窗口，浏览器点 Authorize 即可。

**网络备注（2026-12-17 起）**：GitHub 网页与 https push 已直连可用（走 `-c http.proxy= -c https.proxy=` 绕过本机 502 代理）；`hub.docker.com` 仍不可达。

## 8. 关键文件索引

| 路径 | 内容 |
|---|---|
| `opsforge/core/` | 基础层：config/credentials/ssh/safety/audit/output/scoring/registry + v0.2 clients/notify/report/scheduler |
| `opsforge/inspectors/` | 能力层：system / database / devops / cicd |
| `opsforge/cli/` | 五个 CLI 入口（ops/db_ops/devops_ops/cicd_ops/service_ops）+ 公共参数 |
| `opsforge/console/` | Web 控制台（server/api/runner/config_view + web 三件套，含客户管理页） |
| `docs/` | 架构 / 配置字典 / 快速上手 / CLI 参考 / 安全模型 / 代运维 CLI / 产品说明书 / 本文档 |
| `assets/.env.example` | 配置模板（占位符，可安全公开） |
| `tests/` | 286 个单测（SSH/远端全 mock；含 T-8 回归 + 静态资源随包分发） |
| `.github/workflows/` | ci.yml（ruff+pytest+结构检查）与 release.yml（tag 构建发布） |
| `scripts/make_demo_gif.py` | 生成 README 首屏 `assets/demo.gif`（Pillow 绘制，取自 docs/examples 真实样例） |
| `assets/demo.gif` | README 演示动图（1000×560，40 帧），v0.3.0 新增 |
| `docs/LAUNCH_KIT.md` | 发布与投递物料（Show HN / Reddit / V2EX / awesome-lists / PyPI 步骤 / 7 天节奏） |
| `../opsforge-sales/` | 商业物料：套餐定价、接入路线图、获客手册、地推作战手册（04）、地推单页（A5 双面）、合同/接入表单模板、样例报告、落地页 |
| `../ops-delivery/` | 交付包：15 个运维软件安装包 + SHA256 校验 + 安装/联动/排障/入场执行文档 + OpsConsole Team 产品 |
