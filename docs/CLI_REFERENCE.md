# CLI 命令参考（CLI REFERENCE）

> 本文列出四个 CLI 的命令与公共参数。参数名以源码 argparse 定义为最终准；本文基于架构契约 [`ARCHITECTURE.md`](ARCHITECTURE.md) §5.1 编写。

## 公共参数（所有 CLI 的每个子命令均支持）

| 参数 | 默认 | 说明 |
|---|---|---|
| `--env-file PATH` | 自动搜索 | 指定 `.env` 路径，跳过搜索 |
| `--target NAME` | 全部主机 | 按 `name` 或 `host` 选一台 |
| `--hosts-file PATH` | 无 | 主机清单 JSON（对象或数组） |
| `--json` | False | 输出统一 envelope；否则人类可读文本 |
| `--force` | False | 确认执行危险/有副作用操作 |
| `--connect-timeout N` | 10 | SSH 连接超时秒 |
| `--timeout N` | 30 | 远端命令超时秒 |
| `--parallel N` | 5 | 多主机并发数 |

**退出码**：`0` 全成功 / `1` 执行失败 / `2` 配置或参数错误 / `130` 用户中断。

## 1. `ops` — SSH 系统运维

```bash
python -m opsforge.cli.ops <子命令> [公共参数]
```

| 子命令 | 说明 | 是否变更类 |
|---|---|---|
| `config` | 显示脱敏配置（认证类型、主机数） | 否 |
| `test` | SSH 连通性测试 | 否 |
| `exec` | 远程执行命令（`command` 为位置参数，如 `exec "df -h"`） | 视命令而定 |
| `inspect` | 系统巡检（CPU/内存/磁盘/负载/网络，分节输出） | 否 |
| `logs` | 查看日志（`--path`、`--lines`） | 否 |
| `service` | 服务管理（`list`/`start`/`stop`/`restart`） | 是（变更需 `--force`） |
| `process` | 进程查看（`list`/`kill`，kill 需 `--force`） | 视操作 |
| `upload` / `download` | 文件传输 | 视操作 |
| `batch` | 多主机批量执行（`--hosts-file` + 命令） | 视命令而定 |

## 2. `db_ops` — 数据库运维

```bash
python -m opsforge.cli.db_ops <子命令> [--db-type mysql|postgres|redis] [公共参数]
```

| 子命令 | 说明 | 是否变更类 |
|---|---|---|
| `ping` | 连通性测试 | 否 |
| `health` | 健康检查（连接数/库大小/复制状态） | 否 |
| `query` | 执行 SQL（默认仅只读，非只读需 `--force`） | 视 SQL |
| `slowlog` | 慢查询（`--limit`） | 否 |
| `size` | 容量统计 | 否 |
| `backup` | 备份（`--backup-dir`，需 `--force`） | 是 |
| `config` | 显示脱敏数据库配置 | 否 |

凭据经远端环境变量下发（`MYSQL_PWD` / `PGPASSWORD` / `REDISCLI_AUTH`），不出现在进程参数中。

## 3. `devops_ops` — DevOps 运维

```bash
python -m opsforge.cli.devops_ops <资源> <操作> [公共参数]
```

| 资源 | 操作 |
|---|---|
| `docker` | `ps` / `images` / `logs` / `inspect` / `restart` / `stop` / `prune` / `compose` |
| `k8s` | `get` / `describe` / `logs` / `restart` / `scale` / `rollout` / `undo` / `apply` / `events` |
| `nginx` | `test` / `reload` / `status` / `logs` / `cert` / `connections` |
| `cron` | `list` / `add` / `remove` |
| `deploy` | 镜像更新 + 自动回滚 / docker compose 发布 |
| `playbook` | 按 JSON 编排顺序执行 steps |
| `report` | 系统 + 容器 + 集群巡检报告汇总 |

变更类操作（`restart`/`stop`/`prune`/`scale`/`undo`/`apply`/`reload`/`add`/`remove`/`deploy`）须 `--force`。Playbook 输入 schema 见 [`examples/playbook.example.json`](examples/playbook.example.json)。

## 4. `cicd_ops` — CI/CD

```bash
python -m opsforge.cli.cicd_ops <平台> <操作> [公共参数]
```

| 平台 | 操作 |
|---|---|
| `jenkins` | `jobs` / `status` / `console` / `build` / `queue` / `nodes` |
| `gitlab` | `projects` / `pipelines` / `pipeline` / `jobs` / `trace` / `trigger` / `retry` / `cancel` / `runners` |

变更类操作（`build`/`trigger`/`retry`/`cancel`）须 `--force`。Token 经 `curl -H` 传递，展示头一律脱敏为 `***`。

## 输出结构

`--json` 时统一 envelope：

```jsonc
{
  "schema": "opsforge/1",
  "command": "ops.inspect",       // 点分命令标识
  "ok": true,
  "exit_code": 0,
  "data": <业务数据>,             // HostResult / BatchResult / InspectResult / HealthReport / ConfigView
  "error": null,                  // 失败时 {"type":"ConfigError","message":"..."}
  "meta": { "generated_at": "...", "elapsed_ms": 1280, "host_count": 2 }
}
```

各 `data` 结构的完整字段定义见 [`CONFIG_REFERENCE.md`](CONFIG_REFERENCE.md) §4。
