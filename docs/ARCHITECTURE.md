# opsforge 架构设计文档（ARCHITECTURE）

| 项目 | 内容 |
|---|---|
| 文档版本 | v1.1 |
| 作者 | 顾图南（Silas Frame，研发部架构师） |
| 日期 | 2026-12-15 |
| 状态 | Phase 1 基线，后续实现以此为准 |
| 上游蓝本 | `linux-ssh-ops` 技能（脚本形态 + OpsConsole 产品形态） |
| v1.1 修订 | 对齐数据模型 A1~A8：私钥口令别名、主机条目字段清单、内存 `free -m` 口径、评分不叠加、审计路径变量、HTTP 头脱敏、Playbook 输入 schema、公共参数约束 |

> 本文是 opsforge 的**实现契约**。所有目录、文件名、接口签名、JSON 结构、退出码均以本文为准。本文只做架构设计，不含实现代码。

---

## 0. 架构来源与演进目标

opsforge 由本地已成熟的 `linux-ssh-ops` 技能工程化演进而来。蓝本已经验证了能力模型与产品形态，但存在以下工程化缺口，本架构逐一解决：

| 蓝本现状 | 问题 | 本架构对策 |
|---|---|---|
| 四个脚本平铺在 `scripts/`，靠 `import ops` 复用 | 无包结构、无版本、无法 `pip install`、模块边界模糊 | 迁移为 Python 包 `opsforge/`，四层分包，`pyproject.toml` 管理 |
| 公共函数（配置/SSH/脱敏/危险拦截/输出）与业务逻辑混在 `ops.py` | 上帝模块（740 行），职责过载 | 拆入 `core/`，每个文件单一职责 |
| 评分 `analyze()` 硬编码在 `console/server.py` | 评分与 Web 强耦合，CLI 无法复用，无法单测 | 下沉为 `core/scoring.py` 纯函数，CLI 与 Console 共用 |
| 审计只在 Console 写，脚本执行不留痕 | 审计覆盖不全，无法还原一次 CLI 变更 | 审计下沉 `core/audit.py`，所有入口统一记录 |
| 数据库/CI 平台用 `if type == ...` 分支 | 新增平台要改多处，违反开闭原则 | `DbAdapter` / `CICDAdapter` 协议 + 注册表 |
| 前端 455 行单文件，HTML/JS/CSS 混杂 | 难维护、难协作 | 拆分为 `index.html` + `app.js` + `style.css` |

**核心原则**：能力不变、接口升级、结构工程化。蓝本的四个 CLI 命令语义、参数名、阈值口径、安全规则全部保留，确保零学习成本迁移。

---

## 1. 项目定位与差异化

### 1.1 一句话价值主张

> **opsforge —— 零依赖、本地优先的自动化运维工具箱：一套 CLI 打通 SSH/数据库/容器/CI/CD，一个本地 Web 控制台完成巡检评分与审计，凭据天生不入代码、不落日志。**

### 1.2 与标杆项目的差异化

| 维度 | opsforge | certimate | Rundeck | Ansible |
|---|---|---|---|---|
| 核心定位 | 轻量运维 + 可视化巡检评分 | 证书自动化签发/续期 | 企业级运维编排平台 | 配置管理与批量编排 |
| 部署形态 | **单目录、本地优先**，`python` 即跑 | 服务端 + Agent | Java 服务 + DB，重 | 控制端 + 被管节点 |
| 运行依赖 | **仅 paramiko 一个可选依赖**，其余标准库 | 多依赖 | JVM + 数据库 | Python + 大量集合 |
| 交互方式 | **CLI + JSON（AI 友好）+ 本地 Web 双形态** | Web | Web/CLI | CLI/YAML |
| 凭据安全 | **环境变量/.env + 全链路脱敏内建** | 凭据存服务端 | 凭据库（Key Storage） | Vault（需另配） |
| 健康评分 | **0-100 可视化评分 + 异常建议**（内建） | 无 | 需插件 | 无 |
| 上手成本 | 复制 `.env` 即用，无需 Agent/数据库 | 中 | 高 | 中 |
| 适用规模 | 中小团队、个人运维、交付给非技术同事 | 证书场景 | 中大型企业 | 中大型基础架构 |

**差异化抓手（对外宣传四个记忆点）**：

1. **零依赖本地优先** —— Python 标准库打底，仅 SSH 需 `paramiko`；控制台只监听 `127.0.0.1`，数据不出本机。
2. **AI 友好 CLI + JSON** —— 每个命令 `--json` 输出统一 envelope（§5.3），退出码语义化，可被 LLM/Agent/流水线直接消费。
3. **可视化巡检评分** —— 一键巡检生成 0-100 健康分、等级、异常项与处置建议（§5.4），把"一堆命令输出"变成"一个可决策的结论"。
4. **凭据安全内建** —— 凭据只从环境变量/`.env` 读取，配置展示、命令回显、审计日志、报告全链路脱敏，破坏性操作强制 `--force`。

---

## 2. 技术选型

| 层次 | 选型 | 理由 |
|---|---|---|
| 语言 | Python 3.9+ | 蓝本即 Python；运维生态友好；3.9 兼容 `list[...]` 等新注解（配合 `from __future__ import annotations`） |
| 核心依赖 | Python 标准库优先；`paramiko>=3.4,<4` 可选 | SSH 之外的能力全部用标准库（`subprocess`/`http.server`/`json`/`argparse`/`concurrent.futures`）；paramiko 唯一硬依赖，且运行时缺失时给出清晰提示，不阻断 `--help`/`config` |
| 数据库访问 | 复用远端原生客户端（`mysql`/`psql`/`redis-cli`），不引入 Python DB 驱动 | 凭据用远端环境变量传递（`MYSQL_PWD`/`PGPASSWORD`/`REDISCLI_AUTH`），不出现在 `ps` 参数中；免安装多驱动 |
| CI/CD 访问 | 远端 `curl` 调 REST API | 同上，免 SDK；Token 经 `-H` 传递并在展示文本中脱敏 |
| 前端 | 原生 HTML + JS + CSS，**零构建** | 无需 Node/npm；Python 直接托管静态文件；交付物即源码，改完刷新即生效 |
| Web 服务 | `http.server.ThreadingHTTPServer` | 标准库、零依赖；并发请求不阻塞；仅绑定 `127.0.0.1` |
| 配置 | `.env`（自研极简解析器）+ 环境变量 | 无 `python-dotenv` 依赖；优先级链明确（§5.1） |
| 数据持久化 | JSONL 审计日志 + JSON 巡检报告 | 追加写、易 grep、易导入 ELK；报告即 JSON envelope，天然可交换 |
| 包管理/发布 | `pyproject.toml`（setuptools）+ `console_scripts` | 标准化打包，一键 `pip install`，提供 `opsforge-*` 命令；便于 PyPI/GitHub Release |
| 测试 | `pytest` + `unittest.mock`（仅开发依赖） | 纯函数（评分/脱敏/配置解析）易单测；SSH/远端命令用 mock，不依赖真实主机 |
| 代码规范 | `ruff`（lint + format），类型注解 | 多成员协作统一风格；CI 强制检查 |

**明确的"不选"**：不引入 FastAPI/Flask（避免依赖膨胀）、不引入前端框架（避免构建链）、不引入数据库（避免服务端化）、不引入 Ansible（保持零 Agent）。

---

## 3. 架构总览与依赖方向

### 3.1 四层模型

```
L4 入口层   cli/*（四个 CLI）          console/web/*（浏览器 UI）
                    │                            │
L3 服务层            │                   console/server + api + runner + config_view
                    │                            │
                    │                            └─(subprocess --json)─► CLI（复用同一能力入口）
                    ▼                            ▼
L2 能力层   inspectors/{system, database, devops, cicd}
                    │
                    ▼
L1 基础层   core/{config, credentials, ssh, safety, audit, output, errors, scoring, registry}
```

**依赖铁律**：

1. **依赖只能向下**：`cli` / `console` → `inspectors` → `core`。
2. **`core` 不依赖任何上层模块**，`core` 内部只允许 `core` 之间的横向引用。
3. **`inspectors` 之间不互相依赖**：`database` 不 import `system`，`devops` 不 import `cicd`；共用能力一律下沉到 `core`。
4. **Console 不直接 import inspectors**：Console 通过 `subprocess` 调 CLI 的 `--json` 输出来使用能力（见 ADR-1），唯一例外是 `core.scoring`（纯函数，直接 import）。
5. **禁止循环依赖**：CI 中以 `import-linter` 或结构测试守住上述规则。

### 3.2 依赖图（Mermaid）

```mermaid
flowchart TD
    subgraph L4["L4 入口层"]
        CLI_OPS["cli/ops.py"]
        CLI_DB["cli/db_ops.py"]
        CLI_DEV["cli/devops_ops.py"]
        CLI_CI["cli/cicd_ops.py"]
        UI["console/web (HTML/JS/CSS)"]
    end
    subgraph L3["L3 服务层"]
        API["console/api.py + server.py"]
        RUNNER["console/runner.py"]
        CV["console/config_view.py"]
    end
    subgraph L2["L2 能力层 inspectors"]
        ISYS["system.py"]
        IDB["database/*"]
        IDEV["devops/*"]
        ICICD["cicd/*"]
        IBASE["base.py (Inspector 协议)"]
    end
    subgraph L1["L1 基础层 core (无对外依赖)"]
        CFG["config.py"]
        CRED["credentials.py"]
        SSH["ssh.py"]
        SAFE["safety.py"]
        AUDIT["audit.py"]
        OUT["output.py"]
        ERR["errors.py"]
        SCORE["scoring.py"]
        REG["registry.py"]
    end

    UI --> API
    API --> RUNNER
    API --> CV
    API --> SCORE
    RUNNER -. "subprocess --json" .-> CLI_OPS
    RUNNER -. "subprocess --json" .-> CLI_DB
    RUNNER -. "subprocess --json" .-> CLI_DEV
    RUNNER -. "subprocess --json" .-> CLI_CI

    CLI_OPS --> ISYS
    CLI_DB --> IDB
    CLI_DEV --> IDEV
    CLI_CI --> ICICD
    CLI_OPS & CLI_DB & CLI_DEV & CLI_CI --> CFG & OUT & ERR

    ISYS & IDB & IDEV & ICICD --> IBASE
    ISYS & IDB & IDEV & ICICD --> CFG & CRED & SSH & SAFE & AUDIT & REG

    IBASE -.-> OUT
    SCORE -.-> ERR
```

### 3.3 关键设计决策（ADR 摘要）

| 编号 | 决策 | 备选方案 | 取舍理由 |
|---|---|---|---|
| ADR-1 | Console 用 `subprocess` 调 CLI `--json` | 进程内直接 import inspectors | 保持"CLI 是唯一能力入口"的单一事实来源；进程隔离，超时/崩溃不拖垮 Server；天然复用退出码与 JSON envelope；Web 与命令行行为完全一致 |
| ADR-2 | 评分下沉为 `core.scoring.analyze()` 纯函数 | 留在 `console/server.py` | CLI 也能产出评分报告；可脱离 Web 单测；评分口径集中一处 |
| ADR-3 | `--json` 统一 envelope（§5.3） | 各命令自由输出数组/对象 | AI/流水线友好；错误结构化；版本可演进；Console 解析统一 |
| ADR-4 | `Protocol` + 注册表扩展点（§6） | `if type == ...` 分支 | 新增能力不改核心代码，符合开闭原则；便于第三方插件 |
| ADR-5 | 脚本迁移为 Python 包 | 保留平铺脚本 | 可安装、可版本化、可测试、命名空间清晰；用 `console_scripts` 保留命令式体验 |

---

## 4. 完整目录结构树（文件级）

> 这是**关键交付物**。`[职责]` 标注每个文件的唯一职责；后续成员严格按此结构落地。

```
opsforge/
├── .github/
│   ├── workflows/
│   │   ├── ci.yml                        [CI：ruff check + pytest + 结构依赖测试，PR/push 触发]
│   │   └── release.yml                   [发布：打 tag 时构建分发包并生成 GitHub Release]
│   ├── ISSUE_TEMPLATE/
│   │   ├── bug_report.md                 [Bug 反馈模板：环境/复现步骤/期望]
│   │   └── feature_request.md            [需求模板：场景/动机/期望接口]
│   ├── PULL_REQUEST_TEMPLATE.md          [PR 模板：变更说明/测试/安全影响检查]
│   └── CODEOWNERS                        [目录属主：core→backend, devops/cicd→devops, web→frontend]
├── docs/
│   ├── ARCHITECTURE.md                   [本文：架构契约]
│   ├── QUICKSTART.md                     [5 分钟上手：安装→配 .env→test→inspect]
│   ├── CLI_REFERENCE.md                  [四 CLI 全命令参考，由命令定义生成/维护]
│   ├── SECURITY.md                       [安全模型、凭据处理、漏洞上报渠道]
│   ├── CONTRIBUTING.md                   [开发环境搭建、提交规范、扩展点开发指南]
│   └── examples/
│       ├── hosts.example.json            [多主机清单示例（对象+数组两种）]
│       └── playbook.example.json         [JSON 编排任务示例]
├── opsforge/                             [★ 主 Python 包]
│   ├── __init__.py                       [包元数据：__version__、__all__]
│   ├── __main__.py                       [python -m opsforge 分发到 cli（可选聚合入口）]
│   ├── core/                             [★ L1 基础层，不依赖上层]
│   │   ├── __init__.py                   [导出常用符号]
│   │   ├── errors.py                     [OpsError 及子类 ConfigError/AuthError/UnsafeOperationError；ExitCode 常量]
│   │   ├── config.py                     [.env 解析、load_config 优先级合并、resolve_hosts 主机解析、env 文件搜索]
│   │   ├── credentials.py                [凭据读取封装、redact() 脱敏、mask() 掩码、敏感键清单]
│   │   ├── ssh.py                        [ssh_connect/run_remote/execute_on_hosts/sftp_put/sftp_get；StrictHostKey 策略]
│   │   ├── safety.py                     [DANGEROUS_PATTERNS、check_dangerous()、require_safe()、只读 SQL 判定]
│   │   ├── audit.py                      [JSONL 审计 append()/read()；写入前统一脱敏；路径可配]
│   │   ├── output.py                     [emit()：--json 输出 envelope / 文本输出 text_formatter]
│   │   ├── scoring.py                    [analyze() 纯函数：巡检结果→0-100 评分报告；阈值常量集中]
│   │   └── registry.py                   [通用 Registry 基类：register()/get()/list()；扩展点基础设施]
│   ├── inspectors/                       [★ L2 能力层]
│   │   ├── __init__.py                   [Inspector Protocol 定义 + INSPECTORS 全局注册表]
│   │   ├── base.py                       [Inspector 抽象基类：name/collect()/register_commands() 契约]
│   │   ├── system.py                     [系统能力：test/exec/inspect/logs/service/process/upload/download/batch]
│   │   ├── database/
│   │   │   ├── __init__.py               [DbAdapter Protocol + DB_ADAPTERS 注册表 + 导出 DatabaseInspector]
│   │   │   ├── base.py                   [DbAdapter 抽象基类：key/default_port/build/dump/*_sql/readonly_pattern]
│   │   │   ├── mysql.py                  [MySQL 适配器：mysql/mysqldump 命令与 health/slowlog/size SQL]
│   │   │   ├── postgres.py               [PostgreSQL 适配器：psql/pg_dump 命令与 SQL]
│   │   │   ├── redis.py                  [Redis 适配器：redis-cli 命令与 INFO/SLOWLOG]
│   │   │   └── inspector.py              [DatabaseInspector 编排：ping/health/query/slowlog/size/backup/config]
│   │   ├── devops/
│   │   │   ├── __init__.py               [导出 DevOpsInspector 与各子模块]
│   │   │   ├── docker.py                 [docker 子命令：ps/images/logs/inspect/restart/stop/prune/compose]
│   │   │   ├── kubernetes.py             [k8s 子命令：get/describe/logs/restart/scale/rollout/undo/apply/events]
│   │   │   ├── nginx.py                  [nginx 子命令：test/reload/status/logs/cert/connections]
│   │   │   ├── cron.py                   [cron 子命令：list/add/remove]
│   │   │   ├── deploy.py                 [发布与回滚：k8s 镜像更新+自动回滚、docker compose 发布]
│   │   │   ├── playbook.py               [JSON 编排执行：steps 顺序执行、continue_on_error、require_force]
│   │   │   ├── report.py                 [巡检报告采集：系统+容器+集群 sections 汇总]
│   │   │   └── inspector.py              [DevOpsInspector 编排：注册 docker/k8s/nginx/cron/deploy/playbook/report]
│   │   └── cicd/
│   │       ├── __init__.py               [CICDAdapter Protocol + CICD_ADAPTERS 注册表]
│   │       ├── base.py                   [CICDAdapter 抽象基类：key/env_keys/auth_header/build/actions]
│   │       ├── jenkins.py                [Jenkins 适配器：jobs/status/console/build/queue/nodes]
│   │       ├── gitlab.py                 [GitLab 适配器：projects/pipelines/pipeline/jobs/trace/trigger/retry/cancel/runners]
│   │       └── inspector.py              [CICDInspector 编排：按 platform 分派到适配器]
│   ├── cli/                              [★ L4 CLI 入口层]
│   │   ├── __init__.py                   [CLI 公共导出]
│   │   ├── common.py                     [add_common_args() 公共参数、build_envelope()、cli_main() 异常→退出码包装]
│   │   ├── ops.py                        [系统运维 CLI：`python -m opsforge.cli.ops`]
│   │   ├── db_ops.py                     [数据库 CLI：`python -m opsforge.cli.db_ops`]
│   │   ├── devops_ops.py                 [DevOps CLI：`python -m opsforge.cli.devops_ops`]
│   │   └── cicd_ops.py                   [CI/CD CLI：`python -m opsforge.cli.cicd_ops`]
│   └── console/                          [★ Web 控制台]
│       ├── __init__.py                   [控制台导出]
│       ├── server.py                     [ThreadingHTTPServer 启动、绑定 127.0.0.1、信号处理]
│       ├── api.py                        [Handler 与路由：GET /api/*、POST /api/*，统一 JSON 响应]
│       ├── runner.py                     [subprocess 调 CLI（--json）+ 超时 + 审计 + 脱敏 + 确认校验]
│       ├── config_view.py                [脱敏配置视图 config_view()：主机/服务清单，凭据只显示 auth 类型]
│       └── web/
│           ├── index.html                [单页骨架：导航 + 5 个 page 容器 + 确认弹窗]
│           ├── app.js                    [前端逻辑：api() 封装、五个页面渲染、命令表单、确认流程、toast]
│           └── style.css                 [全部样式：布局、卡片、评分环、表格、弹窗]
├── tests/                                [pytest 测试]
│   ├── conftest.py                       [fixture：临时 .env、假主机、mock SSH client]
│   ├── test_config.py                    [配置优先级、env 解析、主机清单对象/数组]
│   ├── test_credentials.py               [redact 各敏感模式、config 视图无明文]
│   ├── test_safety.py                    [危险命令命中与非命中、--force 门控]
│   ├── test_scoring.py                   [各阈值边界、等级划分、finding 结构]
│   ├── test_audit.py                     [JSONL 追加、脱敏、读取倒序]
│   ├── test_output.py                    [envelope 结构、text 格式化]
│   ├── test_registry.py                  [注册/覆盖/未找到行为]
│   ├── inspectors/
│   │   ├── test_system.py                [system 各子命令参数构造（mock SSH）]
│   │   ├── test_database.py              [三个 DbAdapter 命令/SQL 构造与只读判定]
│   │   ├── test_devops.py                [docker/k8s/deploy 命令构造与 force 门控]
│   │   └── test_cicd.py                  [jenkins/gitlab URL 构造与 Token 脱敏]
│   └── console/
│       ├── test_api.py                   [各 API 路由状态码、确认拦截、参数校验]
│       └── test_runner.py                [subprocess 调用、超时、审计写入]
├── assets/
│   └── logo.svg                          [项目 Logo（README/徽章用）]
├── .env.example                          [配置模板：SSH/DB/JENKINS/GITLAB 全部变量与注释]
├── .gitignore                            [排除 .env、hosts.json、*.jsonl 审计、__pycache__、dist/、.venv/]
├── requirements.txt                      [运行依赖：paramiko>=3.4,<4]
├── requirements-dev.txt                  [开发依赖：pytest、ruff、build、import-linter]
├── pyproject.toml                        [包元数据、依赖、console_scripts、ruff/pytest 配置]
├── Makefile                              [targets：install/lint/test/build/run/clean]
├── start.bat                             [Windows 一键启动：安装依赖→启动控制台]
├── start.sh                              [Unix 一键启动：venv→安装→启动控制台]
├── LICENSE                               [MIT 许可证]
├── README.md                             [项目主页：徽章、特性、架构图、Quickstart、截图、对比表]
├── CHANGELOG.md                          [版本变更记录]
├── SECURITY.md                           [根目录安全说明（指向 docs/SECURITY.md）]
└── CONTRIBUTING.md                       [根目录贡献指南（指向 docs/CONTRIBUTING.md）]
```

---

## 5. 核心抽象与接口约定

### 5.1 统一 CLI 参数规范

所有四个 CLI 的**每个子命令**都支持以下公共参数（由 `cli/common.py::add_common_args()` 统一注入，禁止各命令重复定义）：

| 参数 | 类型/默认 | 语义 |
|---|---|---|
| `--env-file PATH` | str / 自动搜索 | 指定 `.env` 路径 |
| `--target NAME` | str / 无 | 从主机清单按 `name` 或 `host` 选一台；未指定则操作全部主机 |
| `--hosts-file PATH` | str / 无 | 主机清单 JSON 文件（对象或数组） |
| `--json` | flag / False | 输出 JSON envelope（§5.3）；否则输出人类可读文本 |
| `--force` | flag / False | 确认执行危险/有副作用操作；缺省拒绝 |
| `--connect-timeout N` | int / 10 | SSH 连接超时秒 |
| `--timeout N` | int / 30 | 远端命令超时秒 |
| `--parallel N` | int / 5 | 多主机并发数 |

**配置优先级**（高→低，沿用蓝本）：命令行参数 > 进程环境变量 > `.env` 文件 > 内置默认值（仅端口 22）。
**`.env` 搜索顺序**（先命中先用）：`cwd/.env` > 包根 `/.env` > `~/.opsforge/.env`（兼容回退 `~/.linux_ssh_ops.env`）。
**主机/凭据配置仅经环境变量或 `.env`**（A8）：连接与凭据**不新增** `--host` / `--port` / `--user` / `--password` 公共参数；仅保留上表中的 `--env-file` / `--hosts-file` 指定来源。若某命令确需凭据类命令行覆盖（如 `--db-password`、`--api-token`），**必须**：① 打印 `[WARN]` 提示改用环境变量；② 日志/审计/回显时经 `redact()` 脱敏——与蓝本一致，仅用于隔离测试环境。

**私钥口令字段（A1）**：规范名 `SSH_KEY_PASSPHRASE`，兼容别名 `SSH_PASSPHRASE`；两者同时存在时**规范名优先**。主机条目内对应字段名为 `passphrase`。

**主机条目输入字段清单（A2）**（`SSH_HOSTS` JSON 与 `--hosts-file` 通用，支持对象或数组两种形态）：

| 字段 | 必填 | 说明 |
|---|---|---|
| `name` | 否 | 主机别名，`--target` 可按此匹配；缺省取 `host` 值 |
| `host` | **是** | IP 或域名；缺失即报 `ConfigError` |
| `port` | 否 | SSH 端口，默认继承全局配置（22） |
| `user` | 否 | 登录用户，默认继承全局 `SSH_USER` |
| `password` | 否 | 密码认证凭据（与 `key_path` 二选一） |
| `key_path` | 否 | 私钥路径，配置后优先于 `password` |
| `passphrase` | 否 | 私钥口令，对应环境变量 `SSH_KEY_PASSPHRASE` |

> 主机条目未填写的字段自动继承全局 `SSH_*` 配置（蓝本行为）。

### 5.2 退出码约定

| 退出码 | 含义 | 触发条件 |
|---|---|---|
| `0` | 全部成功 | 所有目标主机、所有步骤成功 |
| `1` | 部分/全部执行失败 | 至少一台主机失败、巡检发现执行错误（业务失败），但配置合法 |
| `2` | 配置/参数错误 | 缺凭据、非法 `.env`、非法 JSON、未知命令、危险操作未加 `--force`、认证失败前的校验错误 |
| `130` | 用户中断 | `KeyboardInterrupt`（Ctrl+C） |

**批量语义**：单台失败不中断其他主机；每台独立结果写入 `data[].ok`；退出码取聚合结果（任一失败即 `1`）。

### 5.3 JSON 输出 schema（envelope v1）

`--json` 时所有命令统一输出以下顶层结构（`cli/common.py::build_envelope()` 生成）：

```jsonc
{
  "schema": "opsforge/1",        // 固定协议版本，便于演进
  "command": "ops.inspect",      // 点分命令标识
  "ok": true,                    // 顶层成功标志；等价于 exit_code==0
  "exit_code": 0,                // 与进程退出码一致
  "data": <业务数据>,            // 各命令结构见下；失败时为 null
  "error": null,                 // 失败时 {"type": "ConfigError", "message": "..."}
  "meta": {
    "generated_at": "2026-12-15T12:05:14",
    "elapsed_ms": 1280,
    "host_count": 2
  }
}
```

**各命令 `data` 结构**：

1. **单主机执行类结果（`HostResult`）** —— `test` / `exec` / `logs` / `service` / `process` / docker/k8s 等：
```jsonc
[
  {
    "host": "web01",              // 主机别名
    "target": "10.0.0.11",        // 目标地址
    "ok": true,
    "exit_code": 0,               // 远端命令退出码
    "stdout": "...", "stderr": "",
    "error": null,                // 连接/认证异常时填 "Type: message"
    "elapsed_ms": 356,
    "command": "df -h"            // 脱敏后的展示命令（凭据已掩码）
  }
]
```

2. **批量汇总（`BatchResult`）** —— `batch` / `playbook`：
```jsonc
{ "total": 5, "succeeded": 4, "failed": 1, "results": [ HostResult, ... ] }
```

3. **巡检采集（`InspectResult`）** —— `ops inspect` / `devops report`，供 `core.scoring` 消费：
```jsonc
[
  {
    "host": "web01", "target": "10.0.0.11", "ok": true,
    "sections": {                 // 按 ===MARKER=== 分节
      "host": "...", "os": "...", "uptime": "...", "cpu": "cores=8\n...",
      "mem": "Mem: 16384 12288 4096 256 2048 4096", "disk": "Filesystem ... 90% ...",
      "load": "1.20 0.98 ...", "net": "..."
    },
    "error": null, "elapsed_ms": 512
  }
]
```
> `mem` 段统一由 `free -m` 采集（MB 纯数字，`Mem: total used free shared buff/cache available`），供 §5.4 解析。解析器同时兼容带 `G`/`M` 后缀的历史输出（如 `16G`、`512M`），统一换算为 MB 后再计算使用率。

**Playbook 输入 schema（A7）** —— `devops playbook <file>` 的编排文件格式：
```jsonc
{
  "name": "生产发布前检查",          // 可选，编排名称
  "description": "发布前基线核查",   // 可选，用途说明
  "continue_on_error": false,        // 可选，默认遇错即停
  "steps": [
    {
      "id": "s1",                    // 可选，步骤标识
      "name": "磁盘检查",            // 可选，缺省 step-<序号>
      "command": "df -h",            // 必填，远端命令
      "target": "web01",             // 可选，指定目标主机 name/host；缺省用全局主机清单
      "timeout": 30,                 // 可选，覆盖 --timeout
      "continue_on_error": false,    // 可选，覆盖顶层设置
      "require_force": false         // 可选，true 表示无 --force 时跳过该步
    }
  ]
}
```
> `steps` 为非空数组，其中 `command` 是唯一必填项；其余字段均有默认值以兼容蓝本既有的 `{name, command, require_force}` 简写格式。

4. **评分报告（`HealthReport`）** —— `core.scoring.analyze()` 返回值（§5.4），Console `/api/analyze` 亦返回它。

5. **脱敏配置（`ConfigView`）** —— `config`：
```jsonc
{ "env_file": "...", "strict_host_key": false, "host_count": 2,
  "hosts": [ {"name":"web01","host":"10.0.0.11","port":22,"user":"root","auth":"key"} ] }
```
> `auth` 仅取 `key` / `password` / `none`；**永不输出密码、私钥、passphrase、Token 明文**。

**错误输出**：捕获 `OpsError`（及子类）时 `ok=false, exit_code=2, data=null, error={"type":..., "message":...}`；消息本身也必须经过 `redact()`。

### 5.4 巡检评分口径（0-100）

**实现位置**：`core/scoring.py::analyze(inspect_results: list[dict]) -> dict`，纯函数，无 I/O、无 SSH。

**算法**：起始 `100` 分 → 对每台主机按规则扣分 → 累加 `findings` → `clamp(0, 100)` → 定级。

| 指标 | 数据来源（sections 字段） | 关注 `warn`（扣分） | 高危 `high`（扣分） |
|---|---|---|---|
| 磁盘使用率 | `disk` 中所有 `N%` 的最大值 | `peak >= 70%` → -8 | `peak >= 85%` → -20 |
| 内存使用率 | `mem` 段（`free -m` 的 MB 纯数字）`Mem: total used ...`，`pct = used/total × 100` | `pct >= 75%` → -6 | `pct >= 90%` → -18 |
| 系统负载 | `load` 1 分钟值 vs `cpu` 中的 `cores=N` | `load > cores` → -5 | `load > 1.5*cores` → -15 |
| 主机连通 | `HostResult.ok` | — | `ok == false` → -25（并 `continue` 跳过该主机其余指标） |
| 容器/集群 | `docker` / `k8s` 段文本 | 含 `Exited|Restarting|CrashLoop|Error` → 每类 -10 | — |

**内存解析口径（A3）**：`mem` 段取 `free -m` 输出，数值为 MB 纯数字；`used/total` 直接相除得百分比。解析器须兼容带后缀的历史/定制输出（`16G → 16384 MB`、`512M → 512 MB`），先统一换算为 MB 再计算。

**不叠加规则（A4）**：同一主机、同一指标在 `warn` 与 `high` 之间**不重复扣分**——命中 `high` 即按 `high` 扣一次分（如磁盘 90% 只扣 20 分，不再叠加 70% 的 8 分），并只产出一条 `severity=high` 的 finding。**该行为由 `tests/test_scoring.py` 锁定**（需覆盖边界值 70/75/85/90 及 high 覆盖 warn 的场景）。

**等级**：`score >= 90` → `健康`；`70 <= score <= 89` → `需关注`；`score <= 69` → `异常`。

**finding 结构**：
```jsonc
{ "severity": "high|warn", "host": "web01", "metric": "disk|memory|load|connect|docker|k8s",
  "value": "90%", "message": "磁盘使用率 90% 过高", "suggestion": "清理日志/临时文件，或扩容挂载点" }
```

**返回报告**：
```jsonc
{ "score": 47, "level": "异常", "host_count": 1, "finding_count": 3,
  "findings": [ finding, ... ], "generated_at": "2026-12-15T12:05:24" }
```

> 阈值常量集中在 `core/scoring.py` 顶部（`THRESHOLDS` 字典），带注释，便于按客户定制；蓝本中散落在 `server.py analyze()` 的逻辑全部迁移至此。

### 5.5 关键 Protocol / 接口

```python
# inspectors/base.py —— 能力检查器契约
class Inspector(Protocol):
    name: str
    def collect(self, hosts: list[dict], cfg: dict, args: Namespace) -> list[dict]: ...
    def register_commands(self, subparsers: Any) -> None: ...

# inspectors/database/base.py —— 数据库适配器契约
class DbAdapter(Protocol):
    key: str                      # mysql / postgres / redis
    default_port: int
    env_keys: tuple[str, ...]
    def build(self, sql: str = "", extra: str = "") -> tuple[str, str]: ...   # (真实命令, 脱敏展示)
    def dump(self, out_path: str) -> tuple[str, str]: ...
    def health_sql(self) -> str: ...
    def slowlog_sql(self, limit: int) -> str: ...
    def size_sql(self) -> str: ...
    readonly_pattern: Pattern[str]  # 只读 SQL 白名单

# inspectors/cicd/base.py —— CI/CD 适配器契约
class CICDAdapter(Protocol):
    key: str                      # jenkins / gitlab
    env_keys: tuple[str, ...]
    def auth_header(self, cfg: dict) -> tuple[str, str]: ...  # (真实 header, 脱敏 header)
    def build(self, cfg: dict, path: str, method: str = "GET", data: str = "") -> tuple[str, str]: ...
    actions: dict[str, str]       # action 名 → 说明；用于注册 CLI 子命令
    mutating_actions: frozenset[str]  # 需 --force 的 action 集合

# core/registry.py —— 通用注册表
class Registry(Generic[T]):
    def register(self, key: str, item: T) -> None: ...
    def get(self, key: str) -> T: ...           # 未找到抛 ConfigError，列出可用 key
    def list(self) -> list[str]: ...
```

---

## 6. 扩展点设计

三个扩展点均遵循"新增文件 + 注册，不改核心逻辑"的开闭原则。

### 6.1 新增一个 Inspector（能力域）

1. 在 `opsforge/inspectors/` 下新建模块（如 `cloud.py`），实现 `Inspector` 协议：`name`、`collect()`、`register_commands()`。
2. 在 `opsforge/inspectors/__init__.py` 的 `INSPECTORS` 注册表注册实例。
3. 在对应 `cli/xxx_ops.py` 调用其 `register_commands()` 挂载子命令（或新建 CLI 入口并在 `pyproject.toml` 增加 `console_scripts`）。
4. 在 `tests/inspectors/` 增加 `test_cloud.py`（mock SSH 验证命令构造与 force 门控）。
5. 复用 `core` 的 SSH/配置/脱敏/审计/输出能力，不重复造轮子；不 import 其他 inspector。

### 6.2 新增一种数据库

1. 在 `opsforge/inspectors/database/` 下新建 `mssql.py`，实现 `DbAdapter` 协议的全部方法（默认端口、`build`/`dump`/`health_sql`/`slowlog_sql`/`size_sql`/`readonly_pattern`）。
2. 在 `database/__init__.py` 的 `DB_ADAPTERS` 注册：`DB_ADAPTERS.register("mssql", MSSQLAdapter())`。
3. **无需改动** `inspector.py`——它通过注册表遍历/查表自动支持 `--db-type mssql`。
4. 在 `assets/.env.example` 增加对应变量说明，`docs/CLI_REFERENCE.md` 补充示例。
5. 凭据务必通过远端环境变量传递（如 `MSSQL_PWD`），`build()` 返回真实命令与脱敏展示二元组。

### 6.3 对接新 CI/CD 平台（如 GitHub Actions）

1. 在 `opsforge/inspectors/cicd/` 下新建 `github_actions.py`，实现 `CICDAdapter` 协议：`env_keys`、`auth_header()`、`build()`、`actions`、`mutating_actions`。
2. 在 `cicd/__init__.py` 的 `CICD_ADAPTERS` 注册 key（如 `github`）。
3. **无需改动** `cicd_ops.py` 的分派逻辑与 `inspector.py`——通用 `cicd` 子命令按 platform 从注册表取适配器。
4. `auth_header()` 必须返回脱敏展示串（如 `Authorization: ***`）；所有 mutating action 加入 `mutating_actions` 以强制 `--force`。

---

## 7. 安全架构

| 安全目标 | 落地机制 | 代码位置 |
|---|---|---|
| 凭据不落代码 | 凭据只从环境变量/`.env` 读取（A8；个别命令的凭据类覆盖参数需 `[WARN]`+脱敏）；源码无硬编码；`.env`/`hosts.json` 在 `.gitignore` | `core/config.py`、`.gitignore` |
| 凭据不落日志/报告 | `core.credentials.redact()` 统一正则脱敏，覆盖两类：① **环境变量** `MYSQL_PWD`/`PGPASSWORD`/`REDISCLI_AUTH`/`SSH_PASSWORD`/`DB_PASSWORD`/`JENKINS_TOKEN`/`GITLAB_TOKEN`/`SSH_KEY_PASSPHRASE`（含别名 `SSH_PASSPHRASE`，A1）；② **HTTP 请求头（非环境变量）** `PRIVATE-TOKEN` 与 `Authorization: Basic`（A6，见下方脱敏清单）。audit/output/runner 写盘前一律调用 | `core/credentials.py`、`core/audit.py`、`console/runner.py` |
| 配置展示脱敏 | `config_view()` 只暴露 `auth` 类型（key/password/none），不回显凭据；`/api/config/raw` 返回 `redact()` 后文本；保存时拒绝含 `***` 的内容 | `console/config_view.py`、`console/api.py` |
| 数据库/CI 凭据传递 | 远端以环境变量前缀传密码（`MYSQL_PWD=...`）；Token 经 `-H` 传递；真实命令与展示命令分离，展示用 `***` | `database/*`、`cicd/*` |
| 破坏性操作二次确认 | **双保险**：CLI 层 `safety.require_safe()`/`need_force()` 无 `--force` 直接拒绝；Console 层 `MUTATING_HINTS` 命中时返回 `409 needs_confirmation`，前端弹窗确认后才带 `confirmed` 重发 | `core/safety.py`、`console/api.py`、`web/app.js` |
| 危险命令拦截 | `DANGEROUS_PATTERNS` 覆盖删根/格式化/覆写磁盘/关机重启/管道执行/fork 炸弹/清空防火墙/删表/停服杀进程；新增平台不能绕过 | `core/safety.py` |
| 只读优先 | 数据库 `query` 默认仅放行只读 SQL（`readonly_pattern`），非只读须 `--force` | `database/*` |
| 仅本地监听 | `ThreadingHTTPServer(("127.0.0.1", port))`，**禁止**绑定 `0.0.0.0`；端口可由 `OPS_CONSOLE_PORT` 配置，默认 8765 | `console/server.py` |
| SSH StrictHostKey | `SSH_STRICT_HOST_KEY=yes` 时 `load_system_host_keys()` + `RejectPolicy()`；默认 `no` 用 `AutoAddPolicy()`；文档建议生产开启并先 `ssh-keyscan` | `core/ssh.py` |
| 最小权限与先测后改 | 文档倡导只读账号巡检、批量前先 `test`/`inspect`、先 `--target` 单台验证 | `docs/SECURITY.md`、`references` 迁移 |
| 审计可追溯 | 每次 CLI/Console 执行追加 JSONL：`ts`/`event`/`actor`/`command`(脱敏)/`ok`/`exit_code`/`elapsed_ms`/`targets`；路径由环境变量 **`OPS_AUDIT_PATH`** 指定，默认 `~/.opsforge/audit.jsonl`（A5） | `core/audit.py` |

**审计日志格式**（JSONL，每行一条，写入前脱敏）：
```jsonc
{"ts":"2026-12-15T12:05:14","event":"script_run","script":"ops.py","command":"ops.py exec df -h","ok":true,"exit_code":0,"elapsed_ms":356,"targets":["web01"]}
```

**脱敏清单分类（A6）**：`redact()` 须区分两类来源，二者都在覆盖范围——
- **环境变量类凭据**（等号赋值形态）：`MYSQL_PWD=***`、`PGPASSWORD=***`、`REDISCLI_AUTH=***`、`SSH_PASSWORD=***`、`DB_PASSWORD=***`、`JENKINS_TOKEN=***`、`GITLAB_TOKEN=***`、`SSH_KEY_PASSPHRASE=***`、`SSH_PASSPHRASE=***`（别名，A1）。
- **HTTP 请求头类凭据**（冒号分隔的 header，非环境变量）：`PRIVATE-TOKEN: ***`、`Authorization: Basic ***`。这两者是 CI/CD 调 API 时经 `curl -H` 传递的请求头，必须以请求头正则脱敏，不得当作环境变量处理。

> 安全红线（写入 `SECURITY.md`）：未经用户明确确认，任何成员**不得**在代码中新增自动添加 `--force` 的逻辑，不得放宽危险命令规则，不得让控制台监听非回环地址。

> 凭据命名规范（A1）：私钥口令一律以 `SSH_KEY_PASSPHRASE` 为规范名写入配置模板与文档，`SSH_PASSPHRASE` 仅作为兼容别名由 `core/config.py` 同时读取（规范名优先），主机条目内联字段统一用 `passphrase`。

---

## 8. 能力迁移映射（蓝本 → 新结构）

| 蓝本文件/函数 | 新位置 | 变化 |
|---|---|---|
| `ops.py::parse_env_file/load_config/resolve_hosts` | `core/config.py` | 逻辑保留，搜索路径兼容旧 `~/.linux_ssh_ops.env` |
| `ops.py::ssh_connect/run_remote/execute_on_hosts/put_tree/get_tree` | `core/ssh.py` | 逻辑保留，补类型注解与 StrictHostKey 文档 |
| `ops.py::DANGEROUS_PATTERNS/check_dangerous/require_safe` | `core/safety.py` | 集中管理，数据库/CI 的 force 门控也复用 |
| `ops.py::emit` | `core/output.py` | 增加 envelope 包装 |
| `ops.py::cmd_*` | `inspectors/system.py` + `cli/ops.py` | 业务拆入 inspector，CLI 只做参数解析与分派 |
| `db_ops.py::command_builder` 的分支 | `inspectors/database/{mysql,postgres,redis}.py` | 改为适配器注册 |
| `devops_ops.py::cmd_*` | `inspectors/devops/*` | 按子域拆文件 |
| `cicd_ops.py::jenkins_action/gitlab_action` | `inspectors/cicd/{jenkins,gitlab}.py` | 改为适配器注册 |
| `server.py::analyze()` | `core/scoring.py` | 纯函数化，阈值常量集中 |
| `server.py::audit()/redact()` | `core/audit.py` / `core/credentials.py` | 下沉共用 |
| `server.py::config_view()` | `console/config_view.py` | 保留并强化 |
| `server.py::run_script()` | `console/runner.py` | 统一经 CLI `--json` + envelope 解析 |
| `web/index.html`（单文件） | `console/web/{index.html,app.js,style.css}` | 拆分，行为不变 |

---

## 9. 任务切分建议（后续成员）

> 分工原则：**按层切分、文件级互斥、接口先行**。`core` 由 backend 独占并优先交付，其余成员按 §5 接口约定并行开发。宋砚秋（Phase 1 数据配置模型）的产出是本分工的输入，需先对齐 `.env` 字段与 JSON schema。

### 9.1 backend-architect（霍承钧，任务 #3）—— 后端核心能力

**独占文件**：
- `opsforge/core/` **全部**：`errors.py`、`config.py`、`credentials.py`、`ssh.py`、`safety.py`、`audit.py`、`output.py`、`scoring.py`、`registry.py`、`__init__.py`
- `opsforge/inspectors/base.py`、`system.py`
- `opsforge/inspectors/database/` **全部**：`base.py`、`mysql.py`、`postgres.py`、`redis.py`、`inspector.py`、`__init__.py`
- `opsforge/cli/` **全部**：`common.py`、`ops.py`、`db_ops.py`、`__init__.py`
- `tests/test_config.py`、`test_credentials.py`、`test_safety.py`、`test_scoring.py`、`test_audit.py`、`test_output.py`、`test_registry.py`、`tests/inspectors/test_system.py`、`tests/inspectors/test_database.py`

**依赖**：宋砚秋的 `.env` 字段清单与 JSON schema（§5.3/§5.4 已给出基线，以其最终模型为准）。
**交付优先序**：先 `core`（errors/config/credentials/ssh/safety/output/audit/scoring/registry）→ 再 `inspectors/system`+`database` → 最后 `cli`。**必须最先交付 `core` 接口**，供其他成员并行。

### 9.2 frontend-developer（苏映棠，任务 #4）—— Web 控制台前端

**独占文件**：
- `opsforge/console/web/index.html`
- `opsforge/console/web/app.js`
- `opsforge/console/web/style.css`

**对接契约**：后端 API 路由与响应结构见 §5.3 / §7；五个页面（概览 / 运维操作 / 巡检报告 / 审计日志 / 配置管理）沿用蓝本 `index.html` 的信息架构；变更类操作必须走确认弹窗（发送 `confirmed: true`）。
**依赖**：`console/api.py` 的路由定义由 backend 提供接口说明（本文已锁定），前端按此契约开发，可用 mock 数据自测。

### 9.3 devops-engineer（韩渡川，任务 #5）—— DevOps/CI/CD 能力与工程化

**独占文件**：
- `opsforge/inspectors/devops/` **全部**：`docker.py`、`kubernetes.py`、`nginx.py`、`cron.py`、`deploy.py`、`playbook.py`、`report.py`、`inspector.py`、`__init__.py`
- `opsforge/inspectors/cicd/` **全部**：`base.py`、`jenkins.py`、`gitlab.py`、`inspector.py`、`__init__.py`
- `opsforge/cli/devops_ops.py`、`opsforge/cli/cicd_ops.py`
- `opsforge/console/` 后端服务层：`server.py`、`api.py`、`runner.py`、`config_view.py`、`__init__.py`
- `tests/inspectors/test_devops.py`、`tests/inspectors/test_cicd.py`、`tests/console/test_api.py`、`tests/console/test_runner.py`
- 工程化：`.github/workflows/ci.yml`、`release.yml`、`Makefile`、`start.bat`、`start.sh`、`pyproject.toml`（构建/`console_scripts` 部分）

**依赖**：`core` 接口与 `cli/common.py`（backend 交付）；评分接口 `core.scoring`（backend 交付）。
**交付优先序**：先 `devops`/`cicd` inspector + 两个 CLI → 再 `console` 服务层 → 最后 CI/CD 流水线与打包。

### 9.4 与数据配置模型（宋砚秋，任务 #2）的对齐点

- `.env.example` 字段命名、`SSH_HOSTS` 主机清单 schema、`HostResult`/`InspectResult`/`HealthReport` JSON schema（§5.3/§5.4）以宋砚秋的最终模型为准；架构已给出基线，若有调整须同步本文与 backend。
- 建议宋砚秋产出：`docs/CONFIG_REFERENCE.md`（配置字段字典）+ `tests/fixtures/` 下的样例 `.env` 与 `hosts.json`，供三位开发成员直接引用。

---

## 10. 架构风险与约束（交付验收检查项）

| 风险/约束 | 检查方式 |
|---|---|
| 循环依赖 / 下层依赖上层 | 结构测试或 `import-linter` 校验 §3.1 铁律 |
| `core` 出现 SSH/业务之外的上层依赖 | code review + 依赖图检查 |
| 凭据明文泄漏到日志/报告/对话 | `tests/test_credentials.py` 覆盖全部敏感模式；`/api/config/raw` 与 audit 单测断言无明文 |
| Console 绑定到非回环地址 | `server.py` 代码审查 + 启动脚本检查，硬编码 `127.0.0.1` |
| 危险操作绕过 `--force` | `tests/test_safety.py` + `tests/console/test_api.py` 覆盖 CLI 与 Web 两条路径 |
| `if type == ...` 式硬编码扩散 | code review：新增数据库/CI 平台必须走注册表 |
| 评分口径漂移 | `tests/test_scoring.py` 锁定各阈值边界与等级 |
| 目录结构与本文不一致 | 实现完成后对照 §4 目录树逐项核验 |

**验收基线**：`make lint && make test` 全绿；`python -m opsforge.cli.ops config/test/inspect --json` 均输出合法 envelope；`start.bat` 启动后五个页面可用且仅 `127.0.0.1` 可访问；危险命令无 `--force` 被拒绝且有审计记录。

---

> 本架构文档为 Phase 1 基线。任何偏离需更新本文并经架构评审后实施。
