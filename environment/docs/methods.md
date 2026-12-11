# 轻量混合版方法

## 运行边界

本版只保留一个运行脚本 `scripts/finalize_nanopubs.py`。Agent 使用平台 PDF/OCR/渲染工具建立当前案例的证据索引，完成原合同直接字段并形成断言草稿；脚本不解析 PDF、不生成科学答案，也不调用旧版 `prepare/plan/merge/verify`。

正常顺序为：保存诚实结果封套；按任务页段建立证据索引；完成答案、译文和异形字段；从指定范围拆出关键断言；进行一次从原文到输出的语义复核；运行最终脚本；只针对明确错误修正并复验。该顺序旨在减少无关全文转换和批处理开销，但未据此宣称实测提速。

## 直接任务账本

`result.json` 先保留全部原合同字段。关键直接答案和译文在 `result.sources[]` 中使用 `field_path` 数组及实际 `paper_id/block_id/quote` 绑定。`task_completion.json` 另记录直接字段状态、逐源块翻译单元、负向检索范围和未决项。

`not_reported` 必须包含具体理由及非空 `searched_scope.pages/block_ids/candidate_ids`；它只表示材料未报告，不表示命题为假。`pending`、`untranslated`、`unresolved`、`cannot_determine` 均阻断成功。`refused` 和 `cannot_determine` 的原始状态及原因由脚本保持不变。

## 从原文到输出的语义复核

Agent 在最终脚本前逐项检查：

1. **原子性**：可分别判断真假的比较、数值结果和因果命题拆开，不把整段摘要放入一条断言。
2. **忠实性与方向**：主体、客体、关系方向、极性、模态、样本、条件、时间、指标、单位和比较对象均由证据支持；相关性不得升级为因果，“不显著”不得升级为完全无效。
3. **证据充分与最小**：证据支撑整条断言及限定；逐片段检查删除后是否仍完整支撑，只在充分时删除。`multi_source` 的每个保留片段都应必要。
4. **指代与覆盖**：用实际上下文解析 `this/it/上述/该方法`；任务指定项和范围内的关键结论均映射到输出或有范围的负向/未决记录，不为数量补齐断言。

机械引文回映射不能替代这些语义判断。`confidence=high` 仅表示未触发硬完整性标记，不是科学真值概率。

## 确定性最终处理

脚本从当前索引复制页码、bbox、表格和工具信息，重算包含来源、SPO、限定和实际锚点的 SHA-256 截断 ID，检查受控关系、重复 ID、直接字段保持和合同结构。

`direct/indirect` 空证据增加 `missing_evidence`；`indirect` 另需非空推论链；`conflicting` 少于两个证据片段增加 `conflict_missing_side`；`multi_source` 少于两个片段增加 `evidence_type_mismatch`。所有有标记或证据不充分的断言留在 JSON 并暂缓 TriG。

带 `field_path` 的直接来源绑定会解析当前字段并回映射引文；错误进入 `verification.direct_binding_errors` 并阻断成功。脚本不推断未提供绑定的字段是否已经完成，覆盖完整性仍由任务账本和 Agent 复核负责。

合格断言从同一最终 JSON 生成 Head、Assertion、Provenance、Publication Info 四图 TriG；导出名单、可读清单和核验报告使用同一组标记。
