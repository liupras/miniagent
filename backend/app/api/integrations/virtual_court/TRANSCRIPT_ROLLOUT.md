# 统一案卷笔录验证

当前接口与字段见 [协议](TRANSCRIPT_PROTOCOL_V3.md)。只使用 common/transcript/generate 路径和统一 camelCase 字段，无旧协议入口。模型仅整理正式发言文本，最终笔录由 Server 按原始身份和流程名称排版。

在 backend 目录执行：

```powershell
.\.venv\Scripts\python.exe -m pytest -q app/test/test_unified_trial.py app/test/test_transcript_v3_fixture_contract.py app/test/test_transcript_v3_models.py app/test/test_transcript_validator.py app/test/test_transcript_service.py app/test/test_virtual_court_transcript_seed.py app/test/test_virtual_court_transcript_api.py app/test/test_transcript_execution.py
```

跨端：在 VirtualCourt 根目录执行 `dotnet run --project Server/Tests/TrialCase/VirtualCourt.TrialCase.ContractTests.csproj -- D:\miniagent\backend`。该测试从空库发布两类案卷，完成庭审后，把实际 Server 请求送入 MiniAgent 本地路由、真实服务及校验器，再由 Server 解析响应；只替换模型 Runner，不调用外部模型。

如获授权进行真实模型烟测，在 backend 目录执行 `python -m scripts.probe_unified_trial`。它使用当前配置的真实模型，将所选本地样例发送到模型服务；先确认数据与目的地，使用当前统一案卷样例，不引用旧接口烟测脚本。结果保留在 Temp。
