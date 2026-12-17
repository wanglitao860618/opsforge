<div align="center">
  <img src="assets/logo.svg" alt="opsforge" width="140">
  <h1>opsforge</h1>
  <p><strong>零依赖、本地优先的自动化运维工具箱</strong></p>
  <p>
    <a href="https://github.com/wanglitao860618/opsforge/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="License"></a>
    <a href="https://github.com/wanglitao860618/opsforge/actions"><img src="https://img.shields.io/github/actions/workflow/status/wanglitao860618/opsforge/ci.yml?branch=main&label=CI" alt="CI"></a>
    <a href="https://github.com/wanglitao860618/opsforge/releases"><img src="https://img.shields.io/github/v/release/wanglitao860618/opsforge" alt="Release"></a>
    <a href="https://github.com/wanglitao860618/opsforge/stargazers"><img src="https://img.shields.io/github/stars/wanglitao860618/opsforge?style=social" alt="Stars"></a>
    <img src="https://img.shields.io/badge/python-3.9%2B-blue.svg" alt="Python">
  </p>
</div>

<p align="center">
  <img src="assets/demo.gif" alt="opsforge 演示：ops inspect 采集两台主机 → 健康分 45 / 100 → 6 项异常与处置建议" width="880">
</p>

---

**一套 CLI 打通 SSH / 数据库 / 容器 / CI/CD，一个本地 Web 控制台完成巡检评分与审计，凭据天生不入代码、不落日志。**

如果你厌倦了为每台机器记一堆命令、为一个巡检报告拼脚本、为一个密码该放哪儿而纠结——opsforge 就是为你准备的。复制一份 `.env`，`python` 直接跑，不需要 Agent、不需要数据库、不需要前端构建。唯一第三方依赖是 `paramiko`（SSH 能力），且缺失时 `--help` 与 `config` 仍可运行。

> **设计信条**：能力不变、接口升级、结构工程化。命令语义与参数沿用成熟蓝本，零学习成本迁移。

---

## 为什么选择 opsforge

| 痛点 | opsforge 的解法 |
|---|---|
| 巡检靠人肉敲命令，结果散落各处 | 一键 `inspect` → 结构化结果 → **0-100 健康分 + 异常项 + 处置建议** |
| 自动化工具越装越重 | **仅一个可选依赖**（SSH 用 `paramiko`），其余全部 Python 标准库 |
| 密码/Token 不知道放哪安全 | 只从环境变量 / `.env` 读取，全链路脱敏，破解「密码进 ps 参数」难题 |
| 脚本输出人能看、机器看不懂 | 每个命令 `--json` 输出统一 envelope，**AI / Agent / 流水线可直接消费** |
| 命令行和界面行为不一致 | Web 控制台通过 `subprocess` 调用同一套 CLI，**单一事实来源** |
| 危险操作误触 | CLI `--force` 门控 + Web 二次确认弹窗，**双保险** |

## 和同类工具比一比

| 维度 | **opsforge** | certimate | Rundeck | Ansible |
|---|---|---|---|---|
| 核心定位 | 轻量运维 + 可视化巡检评分 | 证书自动化签发 | 企业级运维编排 | 配置管理与批量编排 |
| 部署形态 | **单目录、本地优先** | 服务端 + Agent | Java + DB，重 | 控制端 + 被管节点 |
| 运行依赖 | **仅 paramiko（可选）** | 多依赖 | JVM + 数据库 | 大量集合与模块 |
| 交互方式 | **CLI + JSON + 本地 Web** | Web | Web/CLI | CLI/YAML |
| 健康评分 | **内置 0-100** | 无 | 需插件 | 无 |
| 上手成本 | 复制 `.env` 即用 | 中 | 高 | 中 |

## 核心特性

- **四大能力域，一套参数**：`ops`（SSH 系统运维）、`db_ops`（MySQL/PostgreSQL/Redis）、`devops_ops`（Docker/K8s/Nginx/cron/发布回滚/编排）、`cicd_ops`（Jenkins/GitLab）。
- **可视化巡检评分**：磁盘、内存、负载、连通性、容器/集群多维度扣分，输出健康等级与逐条处置建议。
- **AI 友好输出**：`--json` 统一 envelope（`schema/ok/exit_code/data/error/meta`），语义化退出码（0/1/2/130），可被 LLM、Agent、CI 流水线直接解析。
- **凭据安全内建**：`redact()` 覆盖全部敏感键与 HTTP 头；审计日志 JSONL 脱敏落盘；配置视图只显示认证类型，不回显明文。
- **本地 Web 控制台**：原生 HTML/JS/CSS 零构建，五个页面完成配置、运维、巡检、审计、查看，仅监听 `127.0.0.1`。
- **可扩展架构**：`Protocol` + 注册表扩展点，新增数据库 / CI/CD 平台 / 能力域只需「加文件 + 注册」，不动核心逻辑。
- **对外代运维工作流（`service_ops`）**：多客户档案（一客一 `.env`）、定时巡检调度、健康分品牌化 HTML 报告、企微 / 钉钉 / 飞书 / 通用 Webhook 告警推送，把「巡检 → 报告 → 告警 → 留痕」变成可交付给客户的闭环。

## 架构一览

```text
L4 入口层    cli/* (5 个 CLI)            opsforge/console/web/* (浏览器 UI)
                  │                              │
L3 服务层          │                     console/server + api + runner + config_view
                  │                              └─(subprocess --json)─► CLI
                  ▼                              ▼
L2 能力层    inspectors/{system, database, devops, cicd}
                  │
                  ▼
L1 基础层    core/{config, credentials, ssh, safety, audit, output, scoring, registry, errors,
                  clients, notify, report, scheduler}
```

依赖只能向下：`cli / console → inspectors → core`。`core` 不依赖任何上层模块。详见 [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)。

## 快速开始

```bash
# 1. 克隆 & 安装（唯一依赖）
git clone https://github.com/wanglitao860618/opsforge.git
cd opsforge
python -m pip install -r requirements.txt          # paramiko

# 2. 复制配置模板并填凭据（真实凭据只写进 .env，绝不入库）
cp assets/.env.example .env
#   编辑 .env：填 SSH_HOST / SSH_USER / 认证方式

# 3. 验证连通性
python -m opsforge.cli.ops config --json
python -m opsforge.cli.ops test --json

# 4. 一键巡检，拿到健康分
python -m opsforge.cli.ops inspect --json

# 5. 启动本地 Web 控制台（浏览器打开 http://127.0.0.1:8765）
python -m opsforge.console.server
#   Windows 用户也可直接双击 start.bat

# 6.（可选）对外代运维：登记客户 → 巡检 → 出报告 → 配告警
python -m opsforge.cli.service_ops clients add 客户A D:/clients/clientA/.env
python -m opsforge.cli.service_ops report --client 客户A --alert
```

> 完整 5 分钟上手见 [`docs/QUICKSTART.md`](docs/QUICKSTART.md)，全命令见 [`docs/CLI_REFERENCE.md`](docs/CLI_REFERENCE.md)，代运维工作流见 [`docs/SERVICE_CLI.md`](docs/SERVICE_CLI.md)。

## 命令示例

```bash
# SSH 系统运维（exec 的命令是位置参数）
python -m opsforge.cli.ops exec "df -h" --target web01 --json
python -m opsforge.cli.ops inspect --json
python -m opsforge.cli.ops batch --hosts-file hosts.json --json

# 数据库巡检（凭据经远端环境变量传递，不进 ps 参数）
python -m opsforge.cli.db_ops ping --json
python -m opsforge.cli.db_ops health --db-type mysql --json
python -m opsforge.cli.db_ops slowlog --limit 10 --json

# DevOps / CI-CD
python -m opsforge.cli.devops_ops docker ps --json
python -m opsforge.cli.devops_ops k8s get --resource pods --json
python -m opsforge.cli.cicd_ops jenkins build --job deploy-demo --force --json

# 对外代运维（多客户 / 报告 / 告警 / 定时调度）
python -m opsforge.cli.service_ops clients add 客户A D:/clients/clientA/.env --note "标准版"
python -m opsforge.cli.service_ops inspect --client 客户A --json
python -m opsforge.cli.service_ops report --client 客户A --out reports/clientA.html
python -m opsforge.cli.service_ops notify --client 客户A --dry-run      # 演练；真正外发加 --force
python -m opsforge.cli.service_ops schedule daemon --interval 3600 --alert --report-dir reports/
python -m opsforge.cli.cicd_ops gitlab pipelines --project my-group/my-app --json
```

一次 `--json` 调用的返回结构：

```json
{
  "schema": "opsforge/1",
  "command": "ops.inspect",
  "ok": true,
  "exit_code": 0,
  "data": [{ "host": "web01", "target": "10.0.0.11", "ok": true,
             "sections": { "disk": "...", "mem": "16384 12288 ...", "load": "..." } }],
  "error": null,
  "meta": { "generated_at": "2026-12-15T12:05:14", "elapsed_ms": 1280, "host_count": 1 }
}
```

## 安全

- 凭据仅从环境变量 / `.env` 读取，`.env` 已在 `.gitignore` 中排除。
- 破坏性操作须显式 `--force`；Web 控制台变更类操作需二次确认。
- 控制台仅绑定 `127.0.0.1`。生产环境建议设置 `SSH_STRICT_HOST_KEY=yes`。

发现漏洞请通过 GitHub 私有漏洞报告提交，不要公开 Issue。详见 [`SECURITY.md`](SECURITY.md)。

## 文档

- [架构设计](docs/ARCHITECTURE.md) — 模块划分、依赖铁律、ADR、扩展点
- [配置参考](docs/CONFIG_REFERENCE.md) — 字段字典、主机清单 schema、JSON 契约
- [快速上手](docs/QUICKSTART.md) — 5 分钟跑通
- [CLI 参考](docs/CLI_REFERENCE.md) — 全命令参数
- [安全模型](docs/SECURITY.md) — 凭据处理与加固
- [贡献指南](CONTRIBUTING.md) — 开发环境与扩展点开发

## 路线图

- [x] 四大 CLI 能力域 + 统一 envelope
- [x] 巡检评分 0-100 + 处置建议
- [x] 本地 Web 控制台 + 审计日志
- [x] 插件化注册表（数据库 / CI-CD / Inspector）
- [ ] GitHub Actions 适配器
- [ ] 巡检报告导出 PDF / 推送到 IM
- [ ] 更多数据库适配器（MSSQL / MongoDB）

## 贡献

欢迎 Issue 与 PR！新增数据库 / CI-CD 平台只需实现对应适配器并注册，无需改动核心逻辑。请先阅读 [`CONTRIBUTING.md`](CONTRIBUTING.md)。

## 许可证

[MIT](LICENSE) © 2026 wanglitao860618

---

<div align="center">
  如果 opsforge 帮你少敲了几百条命令，点个 ⭐ 就是最大的鼓励。
</div>
