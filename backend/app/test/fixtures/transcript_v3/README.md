# 统一案卷笔录样例

修订：2026-12-02-unified-case-trial。请求使用共同 CaseInfo、Participant、SpeechRecord；统一 camelCase，删除 isSimulated。旧冻结样例已替换。

13 个样例覆盖空记录、缺字段、未知角色、重复键、内容预算、响应版本及记录对应关系。`verify_fixtures.py` 校验 Schema 和文件哈希；运行时身份、顺序及模型输出另由当前模型、服务与路由测试验证。
