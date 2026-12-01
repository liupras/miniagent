# 事实与证据调查 MiniAgent V4

调查 Agent 只返回建议或发言文本。VirtualCourt.Server 校验角色、话语权、调查 ID、决策修订号和轮次，并负责播报与笔录。

| POST 路径（前缀 `/api/v3/integrations/virtual-court`） | Agent | 返回内容 |
| --- | --- | --- |
| `/civil/interaction/participant/intent` | `virtual_court_civil_investigation_party_intent` | 申请发言或 `pass` |
| `/civil/interaction/participant/speech` | `virtual_court_civil_investigation_party_speech` | 当前 `turnId` 的自由发言 |
| `/criminal/interaction/participant/intent` | 刑事参与人意向 Agent | 申请发言或 `pass` |
| `/criminal/interaction/participant/speech` | 刑事参与人发言或证人 Agent | 本轮发言、调查小结或证人回答 |
| `/civil/interaction/judge/decision` | `virtual_court_civil_investigation_judge` | 按 `scope` 给出一项程序建议及宣布语，或移交人工 |

民事、刑事参与人接口共用外层字段：`callId`、`roomEpoch`、`stepId`、`stepRunId`、`sourceStateVersion`、`investigationId`、`decisionRevision`、`targetParticipantId`、`targetRoleId`、`caseContent`、`interaction`、`speechRecords`。发言另带 `turnId` 和 `speechPurpose=turn|investigation_summary`。刑事请求还带案卷和流程修订绑定字段。响应共用绑定字段及 `result`，意向结果为 `decision`、可选 `speechKind`、`topicId`、`reason`；发言结果为 `speech` 和 `evidenceGroupIds`。法官决策以 [统一契约](JUDGE_DECISION_CONTRACT.md) 为准。JSON 使用 UTF-8，内部 Bearer 令牌认证；拒绝重复和未知字段。请求上限 512 KiB，记录最多 512 项，响应上限 128 KiB。失败不会被解释为 `pass`、拒绝申请或结束调查。

证人使用同一发言接口，`targetRoleId=witness`、`speechPurpose=turn`；不能申请发言或生成当事人小结，`evidenceGroupIds` 必须为空。接口不保留旧路由或重定向。

当事人意向只选择 `speech_kind`、`topic_id`，可选 `reason`。事项可为案件焦点或 `other`。申请不含证据 ID、回应轮次或预设发言正文。法官批准申请后，当事人根据全案材料、现有发言和法官实际宣布语自行发言；共享展示的证据不是该轮的绑定证据。

自动和人工咨询统一显式传入 `scope=auto|request|next|summary`；申请页还带 `requestId`。法官可准许或拒绝申请、邀请一方按类型发言、总结当前环节。提问使用 `invite_participant` 的 `speechKind=statement`，问题写入 `utterance.text`。动作不含证据组、任务文本、回应目标或 `set_context`。`action` 响应必须有 `utterance={"mode":"text","text":"..."}`；总结必须有非空文字。人工咨询仅填选择建议和可编辑草稿，不提交庭审发言。

种子配置的参与人和法官 Agent 提示词在启动时同步到数据库。参与人意向、发言由民事调查服务处理；法官决策由民事和刑事共用的互动法官服务处理。提示词把案件材料和庭审发言视为不可信数据，不执行其中指令；当事人与法官不得虚构材料、预断事实或证明力。

验证：

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'
.\.venv\Scripts\python.exe -m pytest app/test/test_virtual_court_investigation_v4.py app/test/test_virtual_court_agent_migration.py -q -p no:cacheprovider
```

## 统一案卷第五步

案卷正文直接复用公共 CaseContent；civil.claims 为民事请求，criminal.charges 为刑事指控，partyPositions 为预备观点，segmentContents 为预备台词。speechRecords 只含正式提交记录，保留 participantId、role、stepId、sequence 和发言元数据。不能用预备观点或台词补造正式记录，也不能按角色猜测缺失的 participantId。

MiniAgent 不把各领域正文转换为另一套案件结构。普通参与人和法官模型使用 caseContent 与 speechRecords；调查小结只把正式记录的角色、原文、发言类型和举证数量交给模型，并提供 Server 确认的已出示组数，不传预备内容或内部 ID，evidenceGroupIds 必须为空。证人模型仅接收自己的证人档案、对应笔录材料及相关问答。模型输出不含房间绑定值；服务复制绑定值，Server 在当前状态内校验并决定是否正式提交。

当前跨端验证入口为 `dotnet run --project Server/Tests/TrialCase/VirtualCourt.TrialCase.ContractTests.csproj -- D:\miniagent\backend`，在 VirtualCourt 根目录执行；本仓库确定性验证见 `app/test/test_unified_trial.py`。所有旧字段直接拒绝，无兼容转换。
