# 贡献指南（CONTRIBUTING）

感谢你考虑为 opsforge 做贡献！本项目采用四层架构与文件级互斥分工，扩展点设计让「加能力」尽可能简单。

## 开发环境

```bash
git clone https://github.com/wanglitao860618/opsforge.git
cd opsforge
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
python -m pip install -r requirements.txt -r requirements-dev.txt
python -m pip install -e .
make test        # 跑全部单测
make lint        # ruff 检查 + 格式化
```

## 提交规范

提交信息使用 Conventional Commits：

- `feat: 新增 Redis 集群巡检`
- `fix: 修复内存百分比解析 G 后缀的边界`
- `docs: 补充 GitHub Actions 适配器示例`
- `test: 锁定评分不叠加规则`

PR 请关联 Issue，说明变更动机、测试方式与**安全影响**（是否触及凭据/危险操作/网络绑定）。CI 会强制跑 `ruff check` 与 `pytest`。

## 项目结构速览

```text
opsforge/core/        L1 基础层：配置/凭据/SSH/安全/审计/输出/评分/注册表（不依赖上层）
opsforge/inspectors/  L2 能力层：system / database / devops / cicd
opsforge/cli/         L4 CLI 入口：ops / db_ops / devops_ops / cicd_ops
opsforge/console/     Web 控制台：server / api / runner / config_view / web
tests/                pytest 单测（SSH/远端命令一律 mock）
```

依赖铁律：**只能向下依赖**（`cli/console → inspectors → core`）；`core` 不依赖上层；`inspectors` 之间不互相 import。CI 中有结构测试守住这些规则。

## 扩展点开发

### 新增一种数据库（如 MSSQL）

1. 在 `opsforge/inspectors/database/` 新建 `mssql.py`，实现 `DbAdapter` 协议：`key`、`default_port`、`env_keys`、`build()`、`dump()`、`health_sql()`、`slowlog_sql()`、`size_sql()`、`readonly_pattern`。
2. 在 `database/__init__.py` 的 `DB_ADAPTERS` 注册：`DB_ADAPTERS.register("mssql", MSSQLAdapter())`。
3. **无需改动** `inspector.py`——它通过注册表自动支持 `--db-type mssql`。
4. 凭据用远端环境变量传递（如 `MSSQL_PWD`），`build()` 返回 `(真实命令, 脱敏展示)` 二元组。
5. 补 `.env.example` 变量说明、`CLI_REFERENCE.md` 示例、`tests/inspectors/test_database.py` 用例。

### 新增一个 CI/CD 平台（如 GitHub Actions）

1. 在 `opsforge/inspectors/cicd/` 新建 `github_actions.py`，实现 `CICDAdapter`：`env_keys`、`auth_header()`（返回真实头与脱敏头）、`build()`、`actions`、`mutating_actions`。
2. 在 `cicd/__init__.py` 的 `CICD_ADAPTERS` 注册 key。
3. 所有 mutating action 加入 `mutating_actions` 以强制 `--force` / Web 确认。

### 新增一个能力域（如云资源巡检）

1. 在 `inspectors/` 下新建模块，实现 `Inspector` 协议（`name` / `collect()` / `register_commands()`）。
2. 在 `inspectors/__init__.py` 的 `INSPECTORS` 注册表注册实例。
3. 在对应 CLI 调用 `register_commands()` 挂载子命令；复用 `core` 能力，不重复造轮子。
4. 增加 `tests/inspectors/test_xxx.py`（mock SSH，验证命令构造与 force 门控）。

## 编码约定

- Python 3.9+，`from __future__ import annotations`，全量类型注解，ruff 格式化。
- 关键逻辑写中文注释，公开函数写 docstring 说明用途。
- 示例数据一律虚构：`10.0.0.x`、`example.com`、`your_*_here`。
- 单测用 `unittest.mock` 隔离 SSH / subprocess / HTTP，不依赖真实主机或服务。

## 安全红线

任何贡献不得：自动添加 `--force`、放宽危险命令规则、让控制台监听非回环地址、绕过 `redact()`、把真实凭据写入任何文件。详见 [`docs/SECURITY.md`](docs/SECURITY.md)。

## 行为准则

尊重、包容、就事论事。技术分歧以架构契约 [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) 为准；契约本身需要变更时先开 Issue 讨论并经架构评审。
