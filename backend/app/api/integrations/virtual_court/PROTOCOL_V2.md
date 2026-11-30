# JudgeAPI V2 法律检查

V2 仅保留 `POST /api/v2/integrations/virtual-court/judge/law-check`。法官程序决策统一使用 [V3 互动法官接口](JUDGE_DECISION_CONTRACT.md)；旧 `judge/next-action` 和 `judge/decide` 路由已删除。

法律检查通过内部 Bearer 令牌鉴权。请求仅包含 `state_version`、`role`、`text` 和可选 `context`；模型只接收 `latest_speech` 与 `reference_context`。响应决策为 `NO_ACTION`、`EXPLAIN_LAW` 或 `HANDOFF`。只有 `virtual_court_civil_legacy_law_check_judge` 绑定 `intellectual_property_law_search`。

接口接受 UTF-8 JSON，请求体上限 512 KiB，拒绝重复和未知字段。请求契约错误返回 422，模型输出无效返回 502，配置或上游不可用返回 503，上游超时返回 504。
