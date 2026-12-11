# 公开开发样例与历史复核说明

这些文件仅为公开开发用 **QUOTE-ONLY** 夹具，不是正式案例或预制答案，也未重新解析 PDF。`../examples/public_assertions.json` 保留20条旧样例及 SPO/限定词/证据，旧 ID 存于 `legacy_assertion_id`；当前 ID、锚点、质量与导出名单由 hybrid finalizer 重算。本次为 **17 eligible / 3 withheld**；flags：not_minimal=3。 withheld 不是语义判错。

## 历史方法族复核（不是本 hybrid 的合成测试结果）

- 定向样例分层为 **P1/P2/P3 = 7/7/6**。历史首轮定向复核记录为 **14/20**；修订后同一20条的独立 AI Agent 语义复核为 **20/20**。它是 Agent 复核，不是人体人工标注；本次 ID/schema 转换不是新的语义审查。
- 第二次独立 Agent 的声明种子随机样本：**Baseline 19/20，Skill 20/20**。这是另行抽样，不是把上述定向20条重新贴标。
- 保留不利结果：首轮 minimal-quote 指标 **86.79% → 78.63%**；Skill 的请求数和耗时更多。
- 仅有**两次重复**，不作统计显著性推断。以上属于旧 reading14 方法族的公开开发证据，不能当成本 hybrid synthetic tests 的实测结果，也不预测平台得分。
