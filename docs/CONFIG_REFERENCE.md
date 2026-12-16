# opsforge 配置字段字典（CONFIG_REFERENCE）

| 项目 | 内容 |
|---|---|
| 文档版本 | v1.0 |
| 作者 | 宋砚秋（Cyrus Ledger，数据配置模型） |
| 日期 | 2026-12-15 |
| 基线 | `docs/ARCHITECTURE.md` §5.1 / §5.3 / §5.4 / §7；蓝本 `linux-ssh-ops` |

> 本文是三位开发成员（backend / frontend / devops）的**公共配置输入**。字段名以本文为准；与架构基线的差异见文末「建议架构师同步修改的字段」。所有示例值均为虚构占位符。

---

## 1. 配置加载规则

### 1.1 读取优先级（高 → 低）

| 级别 | 含义 |
|---|---|
| P1 | 命令行参数（各变量的对应开关见字典「用途」列） |
| P2 | 进程环境变量 `os.environ` |
| P3 | `.env` 文件 |
| P4 | 内置默认值（架构明确规定仅端口类有内置默认值，其余为空） |

同一变量：**P1 > P2 > P3 > P4**。命令行传密码/Token 时须打印 `[WARN]`，提示改用环境变量。

### 1.2 `.env` 搜索顺序（先命中即用）

1. `Path.cwd() / ".env"`
2. 包根 / Skill 根 `/.env`（蓝本为 `SKILL_ROOT/.env`，工程化后为项目根）
3. `~/.opsforge/.env`
4. 兼容回退：`~/.linux_ssh_ops.env`（蓝本旧路径，保留以平滑迁移）

`--env-file PATH` 显式指定时**跳过搜索**，且文件不存在须报错（`ConfigError`）。

### 1.3 `.env` 解析器行为（沿用蓝本 `parse_env_file`）

- 跳过空行与 `#` 开头行；支持 `export KEY=value` 前缀。
- 以首个 `=` 切分；值两端成对单引号/双引号会被剥离。
- 不解析变量插值（`${VAR}` 不展开），不做类型转换；端口由代码转 `int`。
- 行尾注释不会被自动剥离，请在注释前另起一行。

---

## 2. 配置字段字典

### 2.1 SSH 系统运维

| 变量名 | 所属服务 | 是否敏感 | 默认值 | 读取优先级 | 用途 |
|---|---|---|---|---|---|
| `SSH_HOST` | SSH | 否 | 空 | P2 > P3 > P4 | 单主机地址；未提供 `SSH_HOSTS` / `--hosts-file` 时兜底 |
| `SSH_PORT` | SSH | 否 | `22` | P2 > P3 > P4 | SSH 端口；唯一明确的内置默认值 |
| `SSH_USER` | SSH | 否 | 空 | P2 > P3 > P4 | SSH 登录用户 |
| `SSH_PASSWORD` | SSH | **是** | 空 | P2 > P3 > P4 | 密码认证；与 `SSH_KEY_PATH` 二选一，密钥优先 |
| `SSH_KEY_PATH` | SSH | 否（路径） | 空 | P2 > P3 > P4 | 私钥路径，`~` 需展开；路径本身不含凭据但指向敏感文件 |
| `SSH_KEY_PASSPHRASE` | SSH | **是** | 空 | P2 > P3 > P4 | 私钥口令；架构 §7 脱敏清单的规范名 |
| `SSH_PASSPHRASE` | SSH | **是** | 空 | P2 > P3 > P4 | 蓝本 `ops.py::load_config` 实际读取的别名；新代码须在 `SSH_KEY_PASSPHRASE` 缺失时回退到此名 |
| `SSH_STRICT_HOST_KEY` | SSH | 否 | `no` | P2 > P3 > P4 | `yes/1/true` → 加载 `known_hosts` + `RejectPolicy`；否则 `AutoAddPolicy` |
| `SSH_HOSTS` | SSH | **是**（可内嵌凭据） | 空 | P1 `--hosts-file` > P2 > P3 > P4 | 单行合法 JSON 主机清单，对象/数组两种 schema 均支持 |

> 注：架构 §5.1 的公共参数未定义 `--host/--port/--user/--password`，因此单主机四项不走 P1；蓝本 `load_config` 中预留的 `args.host` 等属性属历史兼容位，实现时不必再暴露为 CLI 开关。

### 2.2 控制台与审计

| 变量名 | 所属服务 | 是否敏感 | 默认值 | 读取优先级 | 用途 |
|---|---|---|---|---|---|
| `OPS_CONSOLE_PORT` | Console | 否 | `8765` | P2 > P3 > P4 | 本地控制台监听端口；绑定地址硬编码 `127.0.0.1`，**不提供** host 变量 |
| `OPS_AUDIT_PATH` | 审计 | 否 | `~/.opsforge/audit.jsonl` | P2 > P3 > P4 | JSONL 审计日志路径；**本次新增建议**，待架构师确认（见文末） |

### 2.3 数据库（通用配置）

| 变量名 | 所属服务 | 是否敏感 | 默认值 | 读取优先级 | 用途 |
|---|---|---|---|---|---|
| `DB_TYPE` | DB | 否 | `mysql` | P1 `--db-type` > P2 > P3 > P4 | 适配器 key：`mysql` / `postgres` / `redis` |
| `DB_HOST` | DB | 否 | `127.0.0.1` | P1 `--db-host` > P2 > P3 > P4 | 数据库地址（由 SSH 跳板上的原生客户端访问） |
| `DB_PORT` | DB | 否 | 按类型：3306 / 5432 / 6379 | P1 `--db-port` > P2 > P3 > P4 | 数据库端口 |
| `DB_USER` | DB | 否 | `root` | P1 `--db-user` > P2 > P3 > P4 | 数据库用户；建议巡检用只读账号 |
| `DB_PASSWORD` | DB | **是** | 空 | P1 `--db-password` > P2 > P3 > P4 | 数据库密码；下发到远端时转为对应客户端环境变量 |
| `DB_NAME` | DB | 否 | 空 | P1 `--db-name` > P2 > P3 > P4 | 库名；Redis 可留空 |
| `DB_BACKUP_DIR` | DB | 否 | `/tmp` | P2 > P3 > P4 | 远端备份目录（`--backup-dir` 可覆盖） |

### 2.4 数据库远端客户端凭据（运行时派生）

> 这三项**不参与优先级链**：由适配器从 `DB_PASSWORD` 生成，作为远端命令的环境变量前缀，避免密码出现在 `ps` 参数中。此处列出仅为约束 `redact()` 的覆盖范围与字段字典完整性。

| 变量名 | 所属服务 | 是否敏感 | 默认值 | 读取优先级 | 用途 |
|---|---|---|---|---|---|
| `MYSQL_PWD` | MySQL | **是** | 派生自 `DB_PASSWORD` | 派生（不读取配置链） | `mysql` / `mysqldump` 密码环境变量 |
| `PGPASSWORD` | PostgreSQL | **是** | 派生自 `DB_PASSWORD` | 派生（不读取配置链） | `psql` / `pg_dump` 密码环境变量 |
| `REDISCLI_AUTH` | Redis | **是** | 派生自 `DB_PASSWORD` | 派生（不读取配置链） | `redis-cli` 认证环境变量 |

### 2.5 Jenkins

| 变量名 | 所属服务 | 是否敏感 | 默认值 | 读取优先级 | 用途 |
|---|---|---|---|---|---|
| `JENKINS_URL` | Jenkins | 否 | 空 | P1 `--server-url` > P2 > P3 > P4 | Jenkins 基址，读取时 `rstrip("/")` |
| `JENKINS_USER` | Jenkins | 否 | 空 | P1 `--api-user` > P2 > P3 > P4 | API 用户名，与 Token 拼成 Basic Auth |
| `JENKINS_TOKEN` | Jenkins | **是** | 空 | P1 `--api-token` > P2 > P3 > P4 | API Token；建议用 Token 而非登录密码 |

### 2.6 GitLab CI

| 变量名 | 所属服务 | 是否敏感 | 默认值 | 读取优先级 | 用途 |
|---|---|---|---|---|---|
| `GITLAB_URL` | GitLab | 否 | 空 | P1 `--server-url` > P2 > P3 > P4 | GitLab 基址，读取时 `rstrip("/")` |
| `GITLAB_TOKEN` | GitLab | **是** | 空 | P1 `--api-token` > P2 > P3 > P4 | 需 `api` 权限的 Access Token |

### 2.7 请求头（非环境变量）

| 名称 | 所属服务 | 是否敏感 | 默认值 | 读取优先级 | 用途 |
|---|---|---|---|---|---|
| `Authorization: Basic` | Jenkins | **是** | 派生自 `JENKINS_USER:JENKINS_TOKEN` 的 base64 | 派生 | 展示串固定为 `Authorization: Basic ***` |
| `PRIVATE-TOKEN` | GitLab | **是** | 派生自 `GITLAB_TOKEN` | 派生 | **HTTP 头名，不是合法 shell 环境变量名**；展示串固定为 `PRIVATE-TOKEN: ***` |

### 2.8 敏感键速查（`redact()` 必须全部覆盖）

`SSH_PASSWORD`、`SSH_KEY_PASSPHRASE`（及别名 `SSH_PASSPHRASE`）、`DB_PASSWORD`、`MYSQL_PWD`、`PGPASSWORD`、`REDISCLI_AUTH`、`JENKINS_TOKEN`、`GITLAB_TOKEN`、`PRIVATE-TOKEN`、`Authorization: Basic`、`SSH_HOSTS`（内嵌口令时）。

脱敏规则：所有值统一替换为 `***`；含 `***` 的配置内容在保存时必须被拒绝，避免二次写入已脱敏文本。

---

## 3. 主机清单 `SSH_HOSTS` 的两种 schema

两种 schema 都经 `resolve_hosts()` 归一化为同一内部主机条目列表。**输出侧**只允许架构 §5.3 的 `ConfigView.auth`（`key` / `password` / `none`），绝不回显凭据。

### 3.1 对象 map（键即别名）

```json
{
  "web01": { "host": "10.0.0.11", "port": 22, "user": "ops", "key_path": "~/.ssh/id_ed25519" },
  "db01":  { "host": "10.0.0.21", "port": 22, "user": "ops", "password": "your_password_here" }
}
```

解析规则：遍历 map，`item = dict(value)`；若条目未带 `name`，用 map 的键补 `entry["name"]`。

### 3.2 数组 list（每项自带别名）

```json
[
  { "name": "web01", "host": "10.0.0.11", "port": 22, "user": "ops", "key_path": "~/.ssh/id_ed25519" },
  { "name": "db01",  "host": "10.0.0.21", "port": 22, "user": "ops", "password": "your_password_here" }
]
```

解析规则：`hosts = [dict(item) for item in parsed]`；`name` 缺失时回退为 `host` 值。

### 3.3 归一化后的主机条目字段

| 字段 | 类型 | 必填 | 默认来源 | 说明 |
|---|---|---|---|---|
| `name` | str | 是 | map 键 / 条目自带 / 回退 `host` | 别名，`--target` 匹配用 |
| `host` | str | **是** | — | 缺失即报 `ConfigError` |
| `port` | int | 否 | `SSH_PORT` → 22 | — |
| `user` | str | 否 | `SSH_USER` | — |
| `password` | str | 否 | `SSH_PASSWORD` | 与 `key_path` 二选一 |
| `key_path` | str | 否 | `SSH_KEY_PATH` | 存在时优先于 `password` |
| `passphrase` | str | 否 | `SSH_KEY_PASSPHRASE`（兼容 `SSH_PASSPHRASE`） | 私钥口令；**条目级字段名沿用蓝本 `passphrase`** |

### 3.4 解析与选择规则

1. `--hosts-file` 存在时，文件内容**优先于** `SSH_HOSTS`；文件不存在报错。
2. 解析失败（非合法 JSON / 非对象或数组 / 缺 `host`）一律抛 `ConfigError`。
3. 清单为空时回退单主机配置；若 `SSH_HOST` 或 `SSH_USER` 也为空，报错并提示设置方式。
4. `--target NAME` 按 `name` 或 `host` 精确匹配；无匹配时报错并列出可用别名。
5. 单条主机缺字段时按上表从全局配置 `setdefault` 补齐。

完整示例：`docs/examples/hosts.example.json`（对象式）、`docs/examples/hosts.array.example.json`（数组式）。

---

## 4. JSON 数据契约对齐（§5.3 / §5.4）

### 4.1 Envelope 顶层（所有 `--json` 输出）

```json
{ "schema": "opsforge/1", "ok": true, "exit_code": 0,
  "data": null, "error": null,
  "meta": { "generated_at": "...", "elapsed_ms": 0, "host_count": 0 } }
```

错误路径固定为 `ok=false, exit_code=2, data=null, error={"type":..., "message":...}`，`message` 亦须经脱敏。

### 4.2 五种 `data` 结构核对

| # | 结构 | 字段（严格沿用架构，不得改名） | 样例位置 | 结论 |
|---|---|---|---|---|
| 1 | `HostResult` | `host`, `target`, `ok`, `exit_code`, `stdout`, `stderr`, `error`, `elapsed_ms`，DB/CICD 场景附加 `command`（脱敏展示） | `inspect_report.example.json` 的 `data[]` 同源 | ✅ 一致 |
| 2 | `BatchResult` | `total`, `succeeded`, `failed`, `results[]` | `playbook.example.json` 为该结构的**输入** | ✅ 一致 |
| 3 | `InspectResult` | `host`, `target`, `ok`, `sections`, `error`, `elapsed_ms` | `inspect_report.example.json` → `inspect_envelope.data[]` | ✅ 一致 |
| 4 | `HealthReport` | `score`, `level`, `host_count`, `finding_count`, `findings[{severity,host,metric,value,message,suggestion}]`, `generated_at` | `inspect_report.example.json` → `health_report` | ✅ 一致 |
| 5 | `ConfigView` | `env_file`, `strict_host_key`, `host_count`, `hosts[{name,host,port,user,auth}]` | 由 `.env` + `hosts` 推导 | ✅ 一致 |

> `sections` 为自由 map，架构示例键为 `host/os/uptime/cpu/mem/disk/load/net`；巡检报告额外可含 `docker`/`k8s` 段，供 §5.4 容器/集群规则消费。

### 4.3 评样例子的自洽性校验

`inspect_report.example.json` 的分数按 §5.4 逐项推导：

| 主机 | 指标 | 值 | 规则 | 扣分 |
|---|---|---|---|---|
| web01 | disk | 90% | `peak >= 85%` → high | -20 |
| web01 | memory | 12288/16384 = 75% | `pct >= 75%` → warn | -6 |
| web01 | load | 1.20 vs 8 cores | 未超阈值 | 0 |
| web01 | docker | 含 `Exited` | 每类 -10 | -10 |
| db01 | disk | 72% | `peak >= 70%` → warn | -8 |
| db01 | memory | 6144/8192 = 75% | `pct >= 75%` → warn | -6 |
| db01 | load | 2.10 vs 2 cores | `load > cores`（2.10 > 2）→ warn，且 2.10 < 3 未命中 high | -5 |
| db01 | k8s | 全 `Running` | 未命中 | 0 |

`100 - 55 = 45` → `level = "异常"`（≤69），`finding_count = 6`。

### 4.4 Playbook 输入 schema（架构未定义，本次提议）

`playbook.example.json` 的字段语义：

| 字段 | 层级 | 类型 | 必填 | 说明 |
|---|---|---|---|---|
| `name` | 顶层 | str | 是 | 编排名 |
| `description` | 顶层 | str | 否 | 人类可读说明 |
| `continue_on_error` | 顶层 | bool | 否（默认 false） | 全局默认；单步可覆盖 |
| `steps` | 顶层 | list | 是 | **严格按数组顺序执行** |
| `id` | step | str | 是 | 步骤标识，用于结果定位与审计 |
| `name` | step | str | 否 | 步骤展示名 |
| `command` | step | str | 是 | 远端命令；执行与展示分离，展示须脱敏 |
| `target` | step | str | 否 | 覆盖该步目标主机（缺省用 CLI `--target` 或全部） |
| `timeout` | step | int | 否 | 覆盖该步远端命令超时 |
| `continue_on_error` | step | bool | 否 | 为 true 时本步失败不中断后续步骤，但计入 `failed` |
| `require_force` | step | bool | 是 | 为 true 时该步必须有 `--force` 才可执行；危险命令命中时强制为 true |

输出遵循 §5.3 的 `BatchResult`；`require_force` 是**输入门控**，不出现在输出结构中。

---

## 5. 测试样例使用说明

| 文件 | 用途 |
|---|---|
| `tests/fixtures/.env.sample` | `conftest.py` 复制到 `tmp_path/.env`，作为 `--env-file` 入参；覆盖优先级、`parse_env_file`、`resolve_hosts` 测试 |
| `tests/fixtures/hosts.sample.json` | 对象式主机清单样例，供主机解析与 `ConfigView` 脱敏断言 |
| `docs/examples/hosts.example.json` | 对象式文档示例（三台主机，含密码/密钥两种认证） |
| `docs/examples/hosts.array.example.json` | 数组式文档示例 |
| `docs/examples/playbook.example.json` | 编排 schema 示例（顺序、`continue_on_error`、`require_force`） |
| `docs/examples/inspect_report.example.json` | InspectResult + HealthReport 字段对齐样例（评分自洽） |

所有样例 IP 均为 `10.0.0.x`，域名均为 `example.com`，凭据均为 `your_*_here` 占位符。

---

## 6. 建议架构师同步修改的字段

> 以下为我严格遵循架构 §5.3/§5.4 字段名做设计时发现的不一致或空白。**本次产出未擅自改名**，请架构师确认后同步 `ARCHITECTURE.md` 并知会 backend / frontend / devops。

| # | 事项 | 架构/蓝本现状 | 我的处理 | 建议动作 |
|---|---|---|---|---|
| A1 | 私钥口令变量名不一致 | 架构 §7 与蓝本 `.env.example` 用 `SSH_KEY_PASSPHRASE`；蓝本 `ops.py::load_config` 实际读 `SSH_PASSPHRASE` | 规范名取 `SSH_KEY_PASSPHRASE`，保留 `SSH_PASSPHRASE` 兼容回退 | 架构补一句别名说明；backend 双读 |
| A2 | 主机条目级口令字段名 | 蓝本条目用 `passphrase`，全局用 `SSH_*` | 条目级保留 `passphrase`，映射到全局 `SSH_KEY_PASSPHRASE` | 架构 §5.3 补「主机条目输入字段清单」 |
| A3 | `mem` 段格式歧义 | §5.3 示例为纯数字 MB（`Mem: 16384 12288 ...`）；蓝本巡检脚本用 `free -h`（`16G`） | 示例按 §5.3 纯数字 MB（`free -m` 风格）构造 | 明确巡检脚本改用 `free -m`，或在 §5.4 规定解析器须支持 `G/M` 后缀，否则 `used/total` 会解析失败 |
| A4 | 同一指标 warn/high 是否叠加 | §5.4 两列各有扣分，未说明互斥 | 样例按「high 覆盖 warn、不重复扣分」构造 | 明确互斥规则并写入 `THRESHOLDS` 注释与 `test_scoring.py` |
| A5 | `OPS_AUDIT_PATH` | §7 说审计路径「可配」，但未命名变量 | 提议 `OPS_AUDIT_PATH`，默认 `~/.opsforge/audit.jsonl` | 确认变量名或给出正式名，避免 backend/devops 各起一个 |
| A6 | `PRIVATE-TOKEN` / `Authorization: Basic` 归类 | §7 将其与 env var 并列称「敏感键」 | 文档标注为**需脱敏的 HTTP 头**，值派生自 Token | 架构中明确标注，防止实现时误当作环境变量读取 |
| A7 | Playbook 输入 schema 缺失 | §5.3 只定义 `BatchResult` 输出 | 提议 §4.4 的输入字段 | 架构师确认后写入 §5.3，供 devops 实现 `playbook.py` |
| A8 | 单主机 CLI 开关缺失 | §5.1 未定义 `--host/--port/--user/--password`，蓝本 `load_config` 却读取对应 `args` 属性 | 按「仅 env/.env 配置」处理，不走 P1 | 架构明确二选一：补齐开关，或声明为历史兼容位不再暴露 |

> 除上述 8 项外，五种 JSON 结构（`HostResult` / `BatchResult` / `InspectResult` / `HealthReport` / `ConfigView`）及 envelope 顶层字段均与架构 §5.3/§5.4 **完全一致**，未做任何改名。
