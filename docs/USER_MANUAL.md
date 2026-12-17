# opsforge 产品使用说明书

**产品名称**：opsforge 本地运维工作站
**版本**：v0.3.0　|　**适用对象**：需要看管服务器/数据库的运维人员、站长、小微技术团队
**一句话介绍**：一条命令巡检你的服务器和数据库，给出 0-100 健康分和处置建议；打开浏览器就能操作，密码永远不进代码和日志。

---

## 1. 这个产品能帮你做什么

| 你想做的事 | opsforge 怎么帮你 |
|---|---|
| 知道服务器现在健不健康 | 一键巡检 → 0-100 健康分 + 异常清单 + 每条的处置建议 |
| 管理多台服务器上的命令执行 | 一个终端窗口管理所有主机，支持单台、批量、定时编排 |
| 看数据库有没有问题 | 连通性、健康检查、慢查询、容量统计、一键备份 |
| 看容器/流水线状态 | Docker、K8s、Nginx、Jenkins、GitLab 状态一站查询 |
| 追查"谁动了服务器" | 每次操作自动记录审计日志（密码自动打码） |
| 怕误操作删库 | 危险命令必须二次确认，不确认绝不执行 |

**特别说明**：opsforge 装在你自己的电脑上，只访问你授权的服务器；数据不出本机，不需要注册任何账号。

## 2. 安装（一次性，约 3 分钟）

**准备**：Windows 10/11 或任意有 Python 3.9+ 的系统。

```text
第 1 步  安装 Python 3.9+（python.org 下载，安装时勾选 "Add to PATH"）
第 2 步  下载/拷贝 opsforge 项目文件夹到任意目录
第 3 步  双击文件夹里的 start.bat（Windows）
        —— 它会自动创建运行环境并启动控制台
第 4 步  浏览器打开 http://127.0.0.1:8765，看到「概览」页面即安装成功
```

喜欢命令行的用户（macOS/Linux 等价操作）：

```bash
cd opsforge
python -m pip install -r requirements.txt
cp assets/.env.example .env      # 然后编辑 .env（见第 3 节）
python -m opsforge.console.server
```

## 3. 首次配置：告诉 opsforge 管理哪台服务器

用记事本打开项目根目录的 `.env` 文件（没有就从 `assets/.env.example` 复制一份改名），填入最基本的三行：

```ini
SSH_HOST=192.168.1.100     ← 你的服务器 IP
SSH_USER=ops               ← 登录用户名
SSH_PASSWORD=你的密码       ← 或改用密钥（推荐，见下）
```

**推荐用密钥（更安全，密码不落盘）**：

```ini
SSH_HOST=192.168.1.100
SSH_USER=ops
SSH_KEY_PATH=C:/Users/你/.ssh/id_rsa
```

**管理多台服务器**：填一行 `SSH_HOSTS`（JSON 格式），或把清单存成文件用 `--hosts-file` 指定。格式示例见 `docs/examples/hosts.example.json`。

> 安全提示：`.env` 文件已在版本库排除清单里，永远不会被上传或分享。请像保管银行卡密码一样保管它（建议 `chmod 600` / 仅本人可读）。

## 4. 开始使用：六个页面

启动控制台后，浏览器左侧导航有六个页面：

### 4.1 概览
开机第一屏：本机配置是否就绪、纳管了几台主机、最近做过什么操作、顶部显示"服务正常/未连接"。**新用户先看这里确认绿灯**。

### 4.2 运维操作
选择工具（ops 系统运维 / db_ops 数据库 / devops_ops 容器运维 / cicd_ops 持续集成）→ 选子命令 → 按提示填参数 → 执行。看结果表格，点开"原始 JSON"可复制给同事或脚本。
**红色徽章**表示该操作有风险：点击后会弹出确认窗，你看清楚命令、点「确认」才会真正执行。**没有任何操作会绕过这个窗口**。

### 4.3 巡检报告（核心卖点）
点击「一键巡检」，稍等几秒：
- 中央大圆环显示 **0-100 健康分**（绿=健康 ≥90，黄=需关注 70-89，红=异常 <70）
- 下方列出每一条异常：哪台主机、什么指标（磁盘/内存/负载/容器）、当前值、**应该怎么办**
- 示例："磁盘使用率 90% 过高 → 清理日志/临时文件，或扩容挂载点"

建议每周巡检一次，把报告页截图存档，健康分趋势就是你服务器的体检记录。

### 4.4 客户管理（v0.2 新增）

对外提供代运维服务时用这一页：把每个客户登记为一条档案（客户名 + 该客户 `.env` 路径，档案里不存任何密码），列表里一键「巡检」「生成报告」。报告是带品牌抬头的单文件 HTML，可直接发给客户或打印成 PDF。

### 4.5 审计日志
所有执行过的操作自动留痕：时间、操作人、命令（密码已自动打码为 ***）、结果、耗时。支持关键字过滤。出现纠纷或故障时，这里就是"谁在什么时候做了什么"的证据。

### 4.6 配置管理
查看当前配置（只显示认证方式，**永不显示密码原文**）；查看 `.env` 打码后的内容。带 *** 的内容不可写回，防止把已打码的文本覆盖真实配置。

## 5. 不开浏览器：命令行速查

| 想做什么 | 命令 |
|---|---|
| 测试服务器连通 | `python -m opsforge.cli.ops test --json` |
| 一键巡检 | `python -m opsforge.cli.ops inspect --json` |
| 在服务器上执行命令 | `python -m opsforge.cli.ops exec "df -h" --target 主机别名 --json` |
| 数据库连通/健康 | `python -m opsforge.cli.db_ops ping --db-type redis --json` |
| 容器状态 | `python -m opsforge.cli.devops_ops docker ps --json` |
| 触发 Jenkins 构建 | `python -m opsforge.cli.cicd_ops jenkins build --job 任务名 --force --json` |

命令后的 `--json` 让结果变成结构化数据，可交给脚本、Excel 或 AI 助手继续处理。全部命令与参数见 `docs/CLI_REFERENCE.md`。

## 6. 对外代运维：把巡检变成可交付服务（v0.2 新增）

如果你给别的公司做运维，用 `service_ops` 把「巡检 → 报告 → 告警 → 留痕」串成服务闭环。每个客户一份独立 `.env`，互不干扰。

| 想做什么 | 命令 |
|---|---|
| 登记一个客户 | `python -m opsforge.cli.service_ops clients add 客户A D:/clients/clientA/.env --note "标准版"` |
| 查看客户列表 | `python -m opsforge.cli.service_ops clients list` |
| 巡检并出健康分 | `python -m opsforge.cli.service_ops inspect --client 客户A --json` |
| 生成品牌化报告 | `python -m opsforge.cli.service_ops report --client 客户A --out reports/客户A.html` |
| 告警通道演练 | `python -m opsforge.cli.service_ops notify --client 客户A --dry-run` |
| 真正发送告警 | `python -m opsforge.cli.service_ops notify --client 客户A --force` |
| 定时巡检（常驻） | `python -m opsforge.cli.service_ops schedule daemon --interval 3600 --alert --report-dir reports/` |

- 客户档案保存在 `~/.opsforge/clients.json`（可用 `OPS_CLIENTS_PATH` 指定），**只存客户名和 `.env` 路径，不存凭据**。
- 告警通道支持企业微信 / 钉钉 / 飞书 / 通用 Webhook，在 `.env` 里配 `OPS_WEBHOOK_*`；健康分低于 `OPS_ALERT_MIN_SCORE`（默认 70）或出现高危项才触发。
- 真正外发告警必须加 `--force`，不加只做演练。完整说明见 `docs/SERVICE_CLI.md`。

## 7. 看懂执行结果

| 字段 | 含义 |
|---|---|
| ok / exit_code | true/0 = 成功；false + exit_code=1 = 执行失败；exit_code=2 = 配置错误或危险操作被拒绝 |
| error.type | UnsafeOperationError = 危险操作未确认；ConfigError = 配置没填对；AuthError = 登录失败 |
| findings[].severity | high = 高危（尽快处理）；warn = 关注（择期处理） |

## 8. 常见问题（FAQ）

**Q1：点「执行」没反应 / 连接不上？**
先到「运维操作」页跑一次 `ops → test`。若提示 AuthError：用户名或密码不对；若提示连接超时：服务器 IP/端口不对、或服务器防火墙没放行 22 端口。

**Q2：为什么有些命令一直让我"确认"？**
那些是变更类操作（重启、删除、发布等）。这是保护机制——宁可多点一次确认，不可误删一次数据。确认窗会完整展示将要执行的命令。

**Q3：巡检报告分数低怎么办？**
不要慌。每条异常都给了建议动作，按 severity 从 high 到 warn 逐条处理。处理完再巡检一次，分数会回来。

**Q4：密码会不会被存到别的地方？**
不会。凭据只在你本机的 `.env` 或环境变量里；日志、报告、界面全部自动打码；`--json` 输出中密码永远是 `***`。

**Q5：可以在公司服务器上长期运行吗？**
可以，但控制台仅供本机访问（127.0.0.1）。多人共用请通过远程桌面进入，不要把端口暴露到局域网。

**Q6：怎么升级/迁移到新电脑？**
拷贝整个项目文件夹 + 你的 `.env`；在新电脑装 Python 后双击 `start.bat` 即可。审计日志默认在 `~/.opsforge/audit.jsonl`，需要历史记录时一并拷走。

## 9. 求助与反馈

- 使用问题：先看 `docs/QUICKSTART.md`（5 分钟上手）与 `docs/CLI_REFERENCE.md`（全命令参考）
- Bug 反馈：GitHub 仓库 Issues（附 `--json` 输出与审计日志截图，**务必先确认没有真实密码**）
- 安全漏洞：请勿公开发 Issue，使用 GitHub 私有漏洞报告
