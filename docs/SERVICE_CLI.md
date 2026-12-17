# 对外代运维工作流（service_ops）

> 适用场景：用一台运维工作站服务多个客户。每个客户一份独立 `.env`（放在客户自己的目录），
> opsforge 只登记「客户名 → .env 路径」映射，不保存任何凭据。

## 1. 它是做什么的

| 子命令 | 作用 |
|---|---|
| `clients` | 客户档案管理：`list` / `add <名称> <.env路径> [--note]` / `remove <名称>` |
| `inspect` | 对指定客户执行系统巡检，输出 0-100 健康分、等级与异常项 |
| `report` | 巡检 + 生成品牌化 HTML 报告（可选 `--alert` 异常时推送告警） |
| `notify` | 告警通道演练 / 测试（默认需 `--dry-run` 或 `--force`） |
| `schedule` | `once` 立即一轮；`daemon` 按间隔常驻巡检全部或指定客户 |

所有命令支持 `--json` 统一 envelope，并纳入审计日志（脱敏）。

## 2. 五步上手

```bash
# 1) 登记客户（客户 .env 放在客户目录，永不入库）
python -m opsforge.cli.service_ops clients add 客户A D:/clients/clientA/.env --note "标准版"
python -m opsforge.cli.service_ops clients list

# 2) 先确认连通性，再巡检
python -m opsforge.cli.ops test --env-file D:/clients/clientA/.env
python -m opsforge.cli.service_ops inspect --client 客户A

# 3) 生成可交付客户的 HTML 报告
python -m opsforge.cli.service_ops report --client 客户A --out reports/客户A-2026-12.html

# 4) 配置群机器人告警（写在客户 .env 里），先演练再实发
python -m opsforge.cli.service_ops notify --client 客户A --dry-run
python -m opsforge.cli.service_ops notify --client 客户A --force

# 5) 常驻定时巡检：每小时一轮，异常才告警
python -m opsforge.cli.service_ops schedule daemon --interval 3600 --alert --report-dir reports/
```

> 带 `--alert` 的 `report` 与 `schedule` 会在「健康分低于阈值 **或** 存在高危异常项」时，
> 向该客户 `.env` 中已配置的全部 webhook 推送告警。健康分高于阈值且无高危项则跳过。
> 客户未配置任何 webhook 时跳过并在结果中说明原因。

## 3. 客户 .env 里要加什么

```ini
# 告警通道（四选一或全配）
OPS_WEBHOOK_WECOM=https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=...
OPS_WEBHOOK_DINGTALK=https://oapi.dingtalk.com/robot/send?access_token=...
OPS_WEBHOOK_FEISHU=https://open.feishu.cn/open-apis/bot/v2/hook/...
OPS_WEBHOOK_URL=https://alerts.example.com/hook
# 告警阈值（健康分低于该值触发），默认 70
OPS_ALERT_MIN_SCORE=70
```

Webhook 地址属于凭据：`redact()` 已覆盖 `OPS_WEBHOOK_*` 变量赋值，控制台与审计不显示完整地址；
`notify --dry-run` 的返回只展示 `wecom (https://qyapi.weixin.qq.com/***)` 形式。

钉钉机器人若启用「关键词」安全设置，关键词请填 `opsforge`（告警消息标题固定以 `opsforge` 开头）。

## 4. 定时巡检怎么长期运行

**Windows（任务计划程序）** 或在服务器上常驻：

```powershell
# 前台常驻（Ctrl+C 退出，退出码 130）
python -m opsforge.cli.service_ops schedule daemon --interval 3600 --alert --report-dir D:\ops\reports
```

生产环境建议交给系统服务管理器守护：

- **Linux**：写一个 `systemd` unit，`ExecStart=/usr/bin/python3 -m opsforge.cli.service_ops schedule daemon --interval 3600 --alert --report-dir /var/lib/opsforge/reports`，设置 `WorkingDirectory` 为项目目录、`Environment=OPS_CLIENTS_PATH=/var/lib/opsforge/clients.json`。
- **Windows**：任务计划程序新建任务，触发器「每天 / 计算机启动时」，操作「启动程序」`python.exe`，参数 `-m opsforge.cli.service_ops schedule daemon --interval 3600 --alert --report-dir D:\ops\reports`，起始于项目目录。
- **无人值守**：`clients.json` 与各客户 `.env` 都必须对该账户可读；webhook 变动后无需重启调度（每轮重新加载客户配置）。

## 5. Web 控制台「客户管理」页

启动控制台后（`python -m opsforge.console.server`），左侧新增「客户管理」：

- 填客户名 + `.env` 路径 + 备注 → 登记客户（写入 `~/.opsforge/clients.json`）；
- 客户列表每行有「巡检」「生成报告」「移除」三个动作：巡检会以真实 SSH 采集并显示健康分与异常项；生成报告写入默认报告目录并显示路径；移除只删登记、不动 `.env`。

控制台只监听 `127.0.0.1`，客户档案接口为 `GET /api/clients`、`POST /api/clients`、`POST /api/clients/delete`。

## 6. 输出结构（--json）

`inspect` 的 `data`：

```json
{
  "client": "客户A",
  "env_file": "D:/clients/clientA/.env",
  "report": {"score": 65, "level": "异常", "host_count": 1, "finding_count": 2,
             "findings": [{"severity": "high", "host": "web01", "metric": "disk",
                           "value": "87%", "message": "磁盘使用率 87% 过高",
                           "suggestion": "清理日志/临时文件，或扩容挂载点"}],
             "generated_at": "2026-12-16T18:37:00"},
  "results": [{"host": "web01", "target": "10.0.0.11", "ok": true, "sections": {}}],
  "hosts": [{"name": "web01", "host": "10.0.0.11", "port": 22, "user": "ops", "auth": "key"}]
}
```

`report` 的 `data` 额外含 `report_path` 与 `notify`（未开启 `--alert` 时为 `null`）。
`schedule daemon` 的 `data.cycles[]` 记录每一轮的每客户得分与报告路径。

## 7. 安全边界

- 客户 `.env` 与 `clients.json` 永不入库（`.gitignore` 已排除 `.env`；`clients.json` 在用户目录）；
- 报告只含健康分、异常项与脱敏主机清单，不含密码 / 私钥 / Token；
- `notify` 真正外发必须显式 `--force`，防止误发到客户群；`--dry-run` 只返回消息体；
- 巡检、报告、调度每轮都会写入审计日志（`OPS_AUDIT_PATH`，默认 `~/.opsforge/audit.jsonl`）；
- 当前巡检采集的是 **Linux 命令**（`df/free/uptime` 等），Windows 主机需走 OpenSSH/WinRM 适配（见接入路线图）。
