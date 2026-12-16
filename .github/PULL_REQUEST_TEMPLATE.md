## 变更说明

<!-- 简述本次 PR 做了什么，关联 issue（如有） -->

Closes #

## 变更类型

- [ ] Bug 修复
- [ ] 新功能
- [ ] 重构 / 工程化
- [ ] 文档

## 测试

<!-- 说明如何验证：新增了哪些测试，如何手动验证 -->

- [ ] `make lint` 通过
- [ ] `make test` 通过
- [ ] 新增/更新了对应单测（mock SSH / subprocess，不依赖真实主机）

## 架构与依赖

- [ ] 遵循依赖铁律：`cli/console → inspectors → core`，无反向依赖
- [ ] 新扩展点走注册表（DbAdapter / CICDAdapter），未引入 `if type == ...` 分支
- [ ] 公共参数使用 `add_common_args`，未重复定义

## 安全影响检查

- [ ] 无硬编码凭据 / 主机；新增配置项已同步 `.env.example` 与 `docs/CONFIG_REFERENCE.md`
- [ ] 新增的 mutating action 已加入 `MUTATING_ACTIONS` 并受 `--force` / Web 确认门控
- [ ] 凭据展示经 `redact()`；命令回显、审计、报告无明文
- [ ] 控制台仍仅绑定 `127.0.0.1`
