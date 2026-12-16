# 5 分钟快速上手（QUICKSTART）

本指南带你从零跑通 opsforge：安装 → 配 `.env` → 验证连通 → 一键巡检 → 启动 Web 控制台。

## 前置要求

- Python 3.9+
- 一台可被 SSH 访问的目标主机（用于真实验证；无主机时也可先跑 `--help` 与 `config` 熟悉接口）
- 目标主机如涉及数据库 / 容器 / CI-CD，需已安装对应原生客户端（`mysql`/`psql`/`redis-cli`/`docker`/`kubectl`/`curl`）

## 第 1 步：安装

```bash
git clone https://github.com/wanglitao860618/opsforge.git
cd opsforge
python -m pip install -r requirements.txt
```

`requirements.txt` 只有一个依赖 `paramiko`（SSH 需要）。其余能力全部基于 Python 标准库。若暂时不连 SSH，`--help` 与 `config` 在没有 paramiko 时也能正常运行。

也可安装为命令行工具：

```bash
python -m pip install -e .
# 之后可使用 opsforge-ops / opsforge-db / opsforge-devops / opsforge-cicd 命令
```

## 第 2 步：配置 `.env`

```bash
cp assets/.env.example .env
```

编辑 `.env`，最小可用配置（密码认证示例）：

```ini
SSH_HOST=10.0.0.11
SSH_PORT=22
SSH_USER=ops
SSH_PASSWORD=your_password_here
```

或使用密钥认证（推荐，密钥优先于密码）：

```ini
SSH_HOST=10.0.0.11
SSH_USER=ops
SSH_KEY_PATH=~/.ssh/id_ed25519
SSH_KEY_PASSPHRASE=your_passphrase_here
```

多台主机用 `SSH_HOSTS`（合法 JSON 单行，对象或数组均可，详见 [`CONFIG_REFERENCE.md`](CONFIG_REFERENCE.md)）：

```ini
SSH_HOSTS={"web01":{"host":"10.0.0.11","user":"ops"},"db01":{"host":"10.0.0.21","user":"ops","password":"your_password_here"}}
```

> **安全提醒**：`.env` 已在 `.gitignore` 中排除，永远不会进版本库。请务必用 `chmod 600 .env`（Unix）限制文件权限。真实凭据不要出现在任何命令参数、日志或截图中。

## 第 3 步：验证连通性

```bash
# 查看脱敏配置（只显示认证类型，不回显密码）
python -m opsforge.cli.ops config --json

# 测试 SSH 连通
python -m opsforge.cli.ops test --json
```

`config` 输出示例：

```json
{
  "schema": "opsforge/1", "command": "ops.config", "ok": true, "exit_code": 0,
  "data": { "env_file": "/path/to/.env", "strict_host_key": false,
            "host_count": 1,
            "hosts": [{ "name": "web01", "host": "10.0.0.11", "port": 22,
                        "user": "ops", "auth": "password" }] },
  "error": null, "meta": { "elapsed_ms": 3, "host_count": 1 }
}
```

## 第 4 步：一键巡检，拿到健康分

```bash
python -m opsforge.cli.ops inspect --json
```

巡检结果喂给评分器后得到 0-100 健康报告：

```json
{
  "score": 82,
  "level": "需关注",
  "host_count": 1,
  "finding_count": 2,
  "findings": [
    { "severity": "warn", "host": "web01", "metric": "disk", "value": "78%",
      "message": "磁盘使用率 78% 偏高", "suggestion": "清理日志或临时文件，评估扩容" }
  ],
  "generated_at": "2026-12-15T12:10:00"
}
```

评分口径：起始 100 分，磁盘 ≥85% 扣 20 / ≥70% 扣 8，内存 ≥90% 扣 18 / ≥75% 扣 6，负载 >1.5×核数扣 15 / >核数扣 5，连通失败扣 25，容器异常每类扣 10。同一指标命中高危时只按高危扣一次。≥90 健康，70-89 需关注，<70 异常。

## 第 5 步：启动本地 Web 控制台

```bash
python -m opsforge.console.server
# Windows 用户可直接双击 start.bat
```

浏览器打开 **http://127.0.0.1:8765**。控制台只监听回环地址，数据不出本机。五个页面：

1. **概览** — 配置状态、纳管主机、最近操作、连通指示
2. **运维操作** — 选 CLI / 子命令 / 参数，实时命令预览，变更类需确认
3. **巡检报告** — 一键巡检，SVG 评分环 + 等级徽章 + 异常项列表
4. **审计日志** — 脱敏的执行记录，支持关键字过滤
5. **配置管理** — 脱敏配置视图，查看 `.env` 脱敏原文

## 常用命令速查

| 场景 | 命令 |
|---|---|
| 远程执行命令 | `python -m opsforge.cli.ops exec "df -h" --target web01 --json`（命令为位置参数） |
| 批量主机 | `python -m opsforge.cli.ops batch --hosts-file hosts.json --json` |
| 数据库健康检查 | `python -m opsforge.cli.db_ops health --db-type mysql --json` |
| 慢查询 | `python -m opsforge.cli.db_ops slowlog --limit 10 --json` |
| 容器状态 | `python -m opsforge.cli.devops_ops docker ps --json` |
| K8s Pod 列表 | `python -m opsforge.cli.devops_ops k8s get --resource pods --json` |
| Jenkins 构建 | `python -m opsforge.cli.cicd_ops jenkins build --job NAME --force --json` |
| GitLab 流水线 | `python -m opsforge.cli.cicd_ops gitlab pipelines --project GROUP/PROJECT --json` |

完整参数见 [`CLI_REFERENCE.md`](CLI_REFERENCE.md)。

## 退出码

| 码 | 含义 |
|---|---|
| 0 | 全部成功 |
| 1 | 执行失败（至少一台主机失败） |
| 2 | 配置 / 参数错误（含危险操作未加 `--force`） |
| 130 | 用户中断（Ctrl+C） |

## 下一步

- 学习 [架构设计](ARCHITECTURE.md) 理解扩展点
- 阅读 [配置参考](CONFIG_REFERENCE.md) 接入更多服务
- 查看 [安全模型](SECURITY.md) 加固生产环境
