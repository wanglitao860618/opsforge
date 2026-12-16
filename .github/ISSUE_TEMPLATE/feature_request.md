---
name: 功能需求
about: 提出一个场景清晰的新能力
title: "[Feature] "
labels: enhancement
assignees: ''
---

## 使用场景
<!-- 你想解决什么问题？当前缺少什么能力？ -->

## 动机
<!-- 为什么现有能力不够？是否有现成的替代方案？ -->

## 期望接口
<!-- 如果涉及 CLI / JSON / 配置字段，请尽量写出期望的命令形态与字段 -->

```text
python -m opsforge.cli.xxx ...
```

## 影响范围
- [ ] 新增 Inspector（能力域）
- [ ] 新增 DbAdapter / CICDAdapter（平台扩展）
- [ ] Console 前端 / API
- [ ] 配置项（.env 字段）
- [ ] 其他

## 安全确认
- [ ] 该需求不会要求硬编码凭据或让控制台监听非回环地址
