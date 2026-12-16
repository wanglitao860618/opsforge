# 安全模型（Security Model）

本文是 opsforge 安全架构的完整说明。面向使用者的简版见仓库根目录 [`SECURITY.md`](../SECURITY.md)。

## 1. 设计目标

opsforge 假设自己运行在一个可能被多人协作、日志可能被集中收集、截图可能被分享的环境里。因此安全不是可选项，而是内建约束：

1. **凭据不进代码** — 源码无任何硬编码口令/Token；`.env`、`hosts.json`、`*.jsonl` 均在 `.gitignore`。
2. **凭据不落日志/报告/界面** — 统一脱敏函数在所有输出边界强制执行。
3. **破坏性操作需显式确认** — CLI 与 Web 双保险，绝不自动放行。
4. **数据不出本机** — 控制台仅绑定回环地址。
5. **最小权限** — 倡导只读账号巡检、先测后改、先单台后批量。

## 2. 凭据处理

### 2.1 来源与优先级

凭据只从三处读取，优先级 **命令行 > 环境变量 > `.env` > 内置默认**：

- 命令行传密码/Token 时会打印 `[WARN]`，提示改用环境变量（仅用于隔离测试环境）。
- `.env` 搜索顺序：`cwd/.env` → 项目根 `/.env` → `~/.opsforge/.env` → 兼容回退 `~/.linux_ssh_ops.env`。
- `--env-file PATH` 显式指定时跳过搜索，文件不存在即报错。

### 2.2 敏感键清单（`redact()` 必须覆盖）

| 类别 | 键 |
|---|---|
| SSH | `SSH_PASSWORD`、`SSH_KEY_PASSPHRASE`（含别名 `SSH_PASSPHRASE`）、`SSH_HOSTS`（内嵌口令时） |
| 数据库 | `DB_PASSWORD` 及派生 `MYSQL_PWD` / `PGPASSWORD` / `REDISCLI_AUTH` |
| Jenkins | `JENKINS_TOKEN`、HTTP 头 `Authorization: Basic ***` |
| GitLab | `GITLAB_TOKEN`、HTTP 头 `PRIVATE-TOKEN: ***` |

> `PRIVATE-TOKEN` 与 `Authorization: Basic` 是 **HTTP 请求头而非环境变量**，由 Token 派生，展示串固定为脱敏形式。实现时不得当作环境变量读取。

所有值统一替换为 `***`。**含 `***` 的配置内容在保存时必须被拒绝**，防止把已脱敏文本二次写回导致凭据丢失。

### 2.3 数据库 / CI-CD 凭据传递

- 数据库：密码经远端环境变量前缀下发（`MYSQL_PWD=... mysql`、`PGPASSWORD=... psql`、`REDISCLI_AUTH=... redis-cli`），不出现在 `ps` 参数中。
- CI/CD：Token 经 `curl -H` 传递；`build()` 同时返回「真实命令」与「脱敏展示命令」二元组，只有后者进入日志与界面。

## 3. 破坏性操作门控

### 3.1 CLI 层

`core.safety` 的危险模式清单覆盖：删根、格式化、覆写磁盘、关机重启、管道执行、fork 炸弹、清空防火墙、删表、停服杀进程等。所有变更类操作无 `--force` 直接拒绝（退出码 2），且拒绝本身也写入审计。

数据库 `query` 默认仅放行只读 SQL（适配器 `readonly_pattern`），非只读须 `--force`。

### 3.2 Web 层

前端把变更类操作标注为 mutating；后端 `runner` 判定为 mutating 且请求未带 `confirmed` 时返回 **HTTP 409** `{needs_confirmation:true, hint:"..."}`；前端弹窗展示风险提示，用户确认后才带 `confirmed:true` 重发。**前端绝不自动注入 `--force`**——确认权始终在人。

## 4. 网络边界

控制台 `ThreadingHTTPServer` 硬编码绑定 `("127.0.0.1", port)`，**禁止**绑定 `0.0.0.0`。端口由 `OPS_CONSOLE_PORT` 配置（默认 8765），不提供 host 变量——从设计上杜绝误暴露到局域网。

如需远程访问，请通过 SSH 隧道或反向代理并自行加认证，不要直接改绑定地址。

## 5. SSH 主机密钥

- 默认 `SSH_STRICT_HOST_KEY=no`，使用 `AutoAddPolicy()`（方便首次接入）。
- 设置 `SSH_STRICT_HOST_KEY=yes` 时加载系统 `known_hosts` 并使用 `RejectPolicy()`，主机密钥不匹配将拒绝连接。
- 生产环境建议开启，并先用 `ssh-keyscan HOST >> ~/.ssh/known_hosts` 预置受信任主机。

## 6. 审计追溯

每次 CLI / Console 执行追加一条 JSONL 到 `OPS_AUDIT_PATH`（默认 `~/.opsforge/audit.jsonl`），写盘前统一脱敏：

```json
{"ts":"2026-12-15T12:05:14","event":"script_run","script":"ops.py",
 "command":"ops.py exec df -h","ok":true,"exit_code":0,"elapsed_ms":356,"targets":["web01"]}
```

审计日志支持按时间倒序读取与关键字过滤，可用于事后核对「谁在什么时候对哪台机器做了什么」。

## 7. 安全红线（贡献者必读）

任何贡献都**不得**：

- 在代码中自动添加 `--force` 或放宽危险命令规则；
- 让控制台监听非回环地址；
- 把凭据写进代码、日志、报告、测试用例或文档示例（示例一律 `your_*_here` / `10.0.0.x` / `example.com`）；
- 绕过 `redact()` 直接输出配置或命令。

违反上述任一条的 PR 将被拒绝。漏洞上报方式见根目录 [`SECURITY.md`](../SECURITY.md)。
