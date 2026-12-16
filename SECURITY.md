# 安全策略（Security Policy）

opsforge 的安全设计原则是：**凭据天生不入代码、不落日志、不回显给界面**。本文说明安全模型、已知边界与漏洞上报方式。完整安全架构见 [`docs/SECURITY.md`](docs/SECURITY.md)。

## 支持版本

| 版本 | 是否接受安全修复 |
|---|---|
| 0.1.x（当前） | ✅ |
| < 0.1 | ❌ 请升级到最新版本 |

## 安全模型速览

- **凭据来源**：仅从环境变量或 `.env` 读取；`.env`、`hosts.json`、`*.jsonl` 均已在 `.gitignore` 中排除，永远不会进入版本库。
- **全链路脱敏**：`core.credentials.redact()` 统一覆盖 SSH/DB/Jenkins/GitLab 口令与 Token、HTTP 头；配置展示、命令回显、审计日志、巡检报告写盘前一律脱敏。
- **破坏性操作双保险**：CLI 层无 `--force` 直接拒绝；Web 控制台命中变更类操作时返回 `409 needs_confirmation`，需用户确认后才执行。前端不会自动注入 `--force`。
- **本地优先**：控制台硬编码绑定 `127.0.0.1`，永不监听 `0.0.0.0`；数据不出本机。
- **先测后改**：设计上鼓励先 `test`/`inspect` 建立基线、先 `--target` 单台验证，再执行批量变更。

## 报告漏洞

如发现安全漏洞，**请不要提交公开 Issue**。请使用 GitHub 仓库的 **Security → Report a vulnerability**（私有漏洞报告）功能提交，包含：

1. 漏洞类型与影响范围；
2. 复现步骤（使用示例数据，不要包含真实凭据）；
3. 你建议的修复方向（可选）。

我们在收到报告后 7 个工作日内回复，确认后协调修复与披露时间。

## 已知边界（非漏洞，但需使用者知悉）

- opsforge 是运维工具，本身**不加密** `.env` 文件；请通过操作系统文件权限（如 `chmod 600`）保护它。
- 远端执行依赖目标主机已安装对应原生客户端（`mysql`/`psql`/`redis-cli`/`docker`/`kubectl`/`curl`）。
- 数据库巡检建议使用**只读账号**；开启 `SSH_STRICT_HOST_KEY=yes` 前请先 `ssh-keyscan` 写入 `known_hosts`。
