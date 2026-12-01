# VirtualCourt 统一案卷笔录接口

`POST /api/v3/integrations/virtual-court/common/transcript/generate`。只使用统一契约，不兼容旧字段。

请求字段：`stateVersion`、`caseRevisionId`、`procedureId`、`procedureRevisionId`、`procedureName`、`caseInfo`、`participants`、`speechRecords`。CaseInfo、Participant 和 SpeechRecord 定义见公共 `case-contract.schema.json`，传输 Schema 见 `transcript-request.schema.json`。

- 案卷和流程修订来自房间创建时的绑定；名称只作显示，正文按持久 stepId 关联。
- speechRecords 仅包含已正式提交的发言，sequence 严格递增；participantId 必须属于案卷并与 role 一致。未知人员不能按角色猜测。
- partyPositions 是预备观点，segmentContents 是预备台词，均不能自动补入笔录。请求不含 isSimulated。
- Server 负责案件资料、到庭人员、阶段/步骤/环节、顺序及最终排版。MiniAgent 模型仅接收 `{records:[{sequence,text}]}`，整理标点和口语，不能增删、合并、拆分、调序或更改原意。
- 成功响应为 `{stateVersion,records:[{sequence,text}]}`；绑定版本由服务复制，模型不得生成。返回数量、sequence 和顺序必须与输入相同。
- Server 对互动发言和宣判保留正式原文；固定发言可采用通过校验的整理文本。AI 失败可使用原始记录，迟到或版本失效的结果不应用。

限制：请求/响应最大 512 KiB；最多 512 条记录、32 位参与人；CaseInfo、participants 与 speechRecords 全部字符串合计不超过 64000 Unicode 码点。text 非空且最多 8000 码点；stageName/stepName 非空且最多 256 码点，segmentName 非空且最多 1024 码点。鉴权与错误处理沿用内部服务公共机制。

本目录新样例替代旧冻结样例；生成依据是第五步 Server 完整庭审导出。
