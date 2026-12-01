# 民事、刑事互动法官决策契约

本契约适用于两个同名接口：

- `POST /api/v3/integrations/virtual-court/civil/interaction/judge/decision`
- `POST /api/v3/integrations/virtual-court/criminal/interaction/judge/decision`

MiniAgent 和 Server 使用同一决策契约，Unity 的正文加载在统一方案第七步接入，民事调查和刑事互动法官共用按 `scope` 和 `interaction.mode` 决策的提示词。两领域共用 `JudgeDecisionRequest`、`JudgeDecisionResponse` 和校验器，不设置旧协议别名。

## 请求

必填绑定字段为 `callId`、`roomEpoch`、`stepId`、`stepRunId`、`sourceStateVersion`、`caseRevisionId`、`caseContentSha256`、`procedureRevisionId`、`procedureSha256`、`courtTypeId`、`targetParticipantId`、`investigationId`、`decisionRevision`。`courtTypeId` 必须与路由领域及 `interaction.mode` 一致；`targetParticipantId` 必须指向案卷中的法官。

`scope` 必填，值为 `auto`、`request`、`next`、`summary`。`request` 必须带当前未锁定申请的 `requestId`，其他 scope 不得带它。`summary` 要求没有待处理申请。`interaction` 包含当前模式、状态、事项、已展示和已出示的证据组、申请、允许发言角色和类型、辩论轮次。每项申请都带 `requestId`、`participantId`、`speechKind`、`topicId`、`reason`、`locked`；两领域的相同业务字段使用相同命名。`caseContent` 直接使用公共案卷正文，包含 civil.claims 或 criminal.charges、partyPositions、证据与证人档案。`speechRecords` 直接使用公共正式发言结构，按 sequence 严格递增，最多 512 条；participantId 必须属于案卷并与 role 一致。partyPositions、segmentContents 是庭前准备内容，不能作为已提交发言。法官决策只接受 `interaction.status=ready` 且无活跃发言轮次。

继续使用房间协议已有的 `investigationId` 名称，刑事辩论也用它标识当前互动实例；不在此步骤全面重命名房间协议。

## 响应

模型只输出 `decision`、相应的 `action` 与 `utterance`，或 `reason`。decision 只能是 action、handoff、defer；invite_participant 等动作名只能放在 action.type，不能作为 decision。MiniAgent 从请求回填 `callId`、`roomEpoch`、`stepRunId`、`sourceStateVersion`、`investigationId`、`decisionRevision`、`scope`，不能让模型生成这些绑定值。`utterance` 统一为 `{ "mode": "text", "text": "..." }`。

| scope | 允许的动作或结果 |
| --- | --- |
| `request` | `grant_request`、`reject_request`；可 `defer` 或 `handoff` |
| `next` | `invite_participant`；可 `handoff` |
| `summary` | `close_investigation`；可 `handoff` |
| `auto` | 当前有效的上述动作；仅刑事辩论可 `next_round`；可 `handoff` |

`invite_participant` 必须给出有效的 `participantId`、本步骤允许的 `speechKind` 和案卷中的 `topicId`。证人仅能使用 `statement`。`close_investigation` 的宣布语必须非空；它在刑事调查和辩论中表示结束当前互动步骤。非法、过期或与工作页不符的建议一律报错，不解释为拒绝申请或结束步骤。

契约代码：[interaction_judge.py](../../../schemas/integrations/virtual_court/interaction_judge.py)；校验代码：[interaction_judge_validator.py](../../../services/virtual_court/interaction_judge_validator.py)。
