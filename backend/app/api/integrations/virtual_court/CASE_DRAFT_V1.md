# 通用案件草案生成 API V1

当前对应统一案卷第四步。唯一接口为 `POST /api/v1/integrations/virtual-court/common/case-drafts/generate`，使用内部 Bearer Token；旧的无 common 别名已删除。

请求保留 `draftContract/documents/context`。Server 使用公共 `CaseContent` Schema 构造 `unified-case-draft-v1`，民事、刑事共用一份结构。材料使用 `sourceDocumentId/name/text`；context 包括案件身份、完整来源目录、绑定流程修订、固定环节的 `stepId/speakerRole/instruction`、数据库角色/请求类别/默认值，以及 Server 任务快照。材料不能覆盖契约和可信 context。

响应为 `{ draft: CaseContent, issues: [...] }`。正文使用 `partyPositions`，两种专属内容分别是 `civil.claims/criminal.charges`；issues 每项恰含 `severity/code/message/sourceRefs`。SourceRef 与公共正文一致，含 `sourceDocumentId/pageStart/pageEnd/quote`。不存在实际发言记录或审核发布元数据。

新生成对象可使用唯一临时 ID；上传文书 ID 和环节 ID 必须复制，不能自行生成。Server 组装时分配正式 UUID、替换内部引用、补充可信元数据并运行业务校验。缺失信息留空并产生 blocking 问题，禁止为通过检查编造。业务缺项可以进入可编辑草稿；结构错误或无效引用不能作为缺项问题绕过。

MiniAgent 校验统一结构、调用方提供的案件身份、来源元数据、文书页码、逐字摘录和环节 ID；Server 复核内部参与人/证据/法律依据引用、金额、角色及受管资源。模型输出失败最多修复一次。通用 Agent 为 `virtual_court_common_case_draft_generator`，无工具绑定；常驻提示词精简为四条通用规则，并同步实际数据库配置。具体字段规则由 Server 请求提供，模型选择继续使用现有配置。

大小边界沿用请求 1 MiB、响应 512 KiB、材料 1～22 份且单份 60000 Unicode 码点、正文合计 512 KiB、契约与上下文各 128 KiB。只允许本地 `$defs` 引用，拒绝远程、动态及循环引用。422 为无效请求，502 为一次修复后仍无效，503 为服务不可用，504 为上游超时。本接口专用日志只记数量、长度和诊断，通用运行时日志沿用现有配置。

完整调用契约见 VirtualCourt `Docs/案件草案生成契约V1.md`。民事和刑事共享样例分别为 `app/test/fixtures/case_draft_v1/civil-contract-v1.json`、`criminal-contract-v1.json`，与 VirtualCourt `Server/Tests/Fixtures/CaseDraftGeneration/` 中同名文件逐字节相同。

```powershell
.\.venv\Scripts\python.exe -m pytest -q app/test/test_case_draft_contract.py app/test/test_virtual_court_case_draft_api.py
```

跨进程测试见 VirtualCourt `Server/Tests/CaseGeneration/README.md`。庭审运行时刑事 AI、判决和笔录契约在第五步接入，本步不增加旧格式回退。
