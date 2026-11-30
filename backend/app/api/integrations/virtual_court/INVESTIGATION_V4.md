# 事实与证据调查 MiniAgent V4

调查 Agent 只返回建议或发言文本。VirtualCourt.Server 校验角色、话语权、调查 ID、决策修订号和轮次，并负责播报与笔录。

| POST 路径（前缀 `/api/v3/integrations/virtual-court`） | Agent | 返回内容 |
| --- | --- | --- |
| `/civil/investigation/participant/intent` | `virtual_court_civil_investigation_party_intent` | 申请发言或 `pass` |
| `/civil/investigation/participant/speech` | `virtual_court_civil_investigation_party_speech` | 当前 `turn_id` 的自由发言 |
| `/civil/interaction/judge/decision` | `virtual_court_civil_investigation_judge` | 按 `scope` 给出一项程序建议及宣布语，或移交人工 |

参与人意向和发言以 VirtualCourt 仓库的 `Docs/Contracts/investigation-v4.schema.json` 与同目录样例为准；法官决策以 [统一契约](JUDGE_DECISION_CONTRACT.md) 为准。JSON 使用 UTF-8，内部 Bearer 令牌认证；拒绝重复和未知字段。请求上限 512 KiB，记录最多 512 项，响应上限 128 KiB。失败不会被解释为 `pass`、拒绝申请或结束调查。

当事人意向只选择 `speech_kind`、`topic_id`，可选 `reason`。事项可为案件焦点或 `other`。申请不含证据 ID、回应轮次或预设发言正文。法官批准申请后，当事人根据全案材料、现有发言和法官实际宣布语自行发言；共享展示的证据不是该轮的绑定证据。

自动和人工咨询统一显式传入 `scope=auto|request|next|summary`；申请页还带 `requestId`。法官可准许或拒绝申请、邀请一方按类型发言、总结当前环节。提问使用 `invite_participant` 的 `speechKind=statement`，问题写入 `utterance.text`。动作不含证据组、任务文本、回应目标或 `set_context`。`action` 响应必须有 `utterance={"mode":"text","text":"..."}`；总结必须有非空文字。人工咨询仅填选择建议和可编辑草稿，不提交庭审发言。

种子配置的参与人和法官 Agent 提示词在启动时同步到数据库。参与人意向、发言由民事调查服务处理；法官决策由民事和刑事共用的互动法官服务处理。提示词把案件材料和庭审发言视为不可信数据，不执行其中指令；当事人与法官不得虚构材料、预断事实或证明力。

验证：

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'
.\.venv\Scripts\python.exe -m pytest app/test/test_virtual_court_investigation_v4.py app/test/test_virtual_court_agent_migration.py -q -p no:cacheprovider
```
