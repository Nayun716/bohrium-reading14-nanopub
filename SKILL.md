---
name: evidence-bound-nanopublication
description: Split claims in real scientific papers into independently falsifiable atomic assertions, bind each to minimum sufficient verbatim evidence with resolvable page/block/table anchors, audit qualifiers and relation direction, and export machine-readable JSON plus standards-structured Nanopublication TriG. Use for Nanopublication generation, evidence-bound claim extraction, assertion verification, structured scientific knowledge units, or paper question answering that must return claim-level provenance. Do not use for general prose editing, full-text translation without claim extraction, unconstrained summarization, or answers when no source evidence is available.
---

# Evidence-bound Nanopublication workflow

完成输入案例指定的科研阅读任务，并把关键结论组织为可独立复核的断言。实际 `/input/case.json`、`task.md`、原论文和 `output_contract` 优先于本文件中的通用示例。

## 不可违反的约束

- 读取真实材料；文件名和领域标签不是内容证据。保留 `case_id` 与全部原始合同字段。
- 首先写出诚实的 `/app/output/result.json`，逐阶段改进。`success`、`partial`、`cannot_determine`、`refused` 不得混用。
- 一条断言只表达一个可独立判断真假的 subject–predicate–object 关系。并列实验结果与因果链拆开，保留条件、样本范围、模态、否定、时间和数值方向。
- `quote` 必须是证据候选原文的子串；`page`、`block_id`、`bbox`、`table_id`/单元格来自实际索引，不能由模型臆造。
- `direct` 表示证据直接陈述断言；`indirect` 必须有推论链；`multi_source` 表示多个来源片段共同支撑；`conflicting` 保留冲突双方。找不到依据时使用 `unsupported`，不补造证据。
- 来源元数据必须来自原文、文件元数据或明确检索记录。未取得的 DOI、ORCID、页码、年份和版本写 `null`，并增加 `uncertainty`。
- 模型只做断言语义拆解、最小证据选择与歧义关系映射。段块切分、锚点、ID、数字/引用/限定词检查、去重、质量检查与 TriG 导出均由脚本执行。

## 1. 建立路径并识别任务边界

设 `SKILL_DIR` 为包含本文件的目录（竞赛安装路径为 `/skills/weekly-skill`），常规路径为：

```text
CASE=/input/case.json
TASK_MD=/input/task.md
INPUT_ROOT=/input
OUTPUT=/app/output
WORK=/app/work
```

读取案例、任务和原始合同，确定指定段落、页码、语种、问题、需要翻译/回答的附加字段以及环境资源。不要把全论文通用转换替代具体任务。读取 `docs/field-dictionary.md` 获取输出字段语义。

## 2. 确定性提取原论文证据

```bash
python "$SKILL_DIR/scripts/pdf_evidence.py" \
  --case "$CASE" --task "$TASK_MD" --input-root "$INPUT_ROOT" \
  --output "$OUTPUT" --work "$WORK" --budget-seconds 420
```

该脚本先保存最小结果，再写入 `document_<name>.json`、对应 `_evidence.jsonl`、可读 Markdown、真实 PNG 预览和运行清单。页面选择与 OCR 交接见 `references/evidence-schema.md`。对扫描页优先使用平台 OCR；没有 OCR 时保留渲染图和人工接管位置，不转写不可读内容。仅需已有证据索引时可直接进入下一步，但不得读取其他案例或先前条件输出。

检查涉及答案的页面预览、双栏顺序、表格矩阵、跨页续段、OCR 置信度和文本冲突。表格采用 `matrix/cells/spans`，图片中的曲线数值不能仅由像素臆测。

## 3. 准备候选并制定预算

```bash
python "$SKILL_DIR/scripts/nanopub_pipeline.py" prepare \
  --case "$CASE" --extracted-dir "$OUTPUT" --output "$OUTPUT" --work "$WORK"

python "$SKILL_DIR/scripts/nanopub_pipeline.py" plan \
  --case "$CASE" --output "$OUTPUT" --work "$WORK" \
  --batch-size 8 --max-batch-chars 6000 --elapsed-seconds <已用秒数>
```

`prepare` 记录候选段、来源元数据候选及其不确定性。`plan` 以摘要/结论、结果、讨论、方法、引言、参考文献的次序分配预算；每批 1–8 段，源文不超过 6000 字符，估算输出不超过 12000 tokens。默认内部投影上限 840 秒，断言批次最多 40，证据复核最多 10 次、来源补全最多 4 次，并保留至少 10 次重试与收尾余量。

检查 `WORK/nanopub/budget_initial.json`、`plan.json` 与 `OUTPUT/budget_plan.json`。投影超预算或批次过多时，脚本会缩小范围并输出排除清单；此时最终状态必须为 `partial`，状态说明和不确定性需列出未覆盖范围。不能为获得 `success` 静默删段。

对任务明确指定的页、段、表或问题，应优先保证这些范围，不被通用优先级挤出。可以缩小批次，不能把 `max-batch-chars` 提高到 6000 以上。需要额外证据判定时，在总计 64 次模型请求内从上述预留额度支出。

## 4. 模型只处理计划批次语义

逐文件读取 `WORK/nanopub/batches/batch_*.json`，严格按其中 `instructions` 和 `controlled_vocabulary` 生成新结果，保存为 `WORK/nanopub/responses/batch_NNN.json`。每个响应覆盖该批全部 `seg_id`，包含：

```json
{
  "batch_id": "batch_001",
  "results": [
    {
      "seg_id": "actual-input-id",
      "assertions": [
        {
          "statement": "self-contained single claim",
          "subject": {"text": "...", "type": null, "identifier": null},
          "predicate": "controlled relation",
          "object": {"text": "...", "type": null, "identifier": null},
          "qualifiers": {"conditions": [], "scope": null, "modality": null, "polarity": "positive", "temporality": null},
          "evidence_type": "direct",
          "evidence": [{"candidate_id": "actual-candidate-id", "quote": "exact minimal source substring", "inference_chain": null}]
        }
      ]
    }
  ]
}
```

要求：

1. 解析 `this/it/上述/该方法`等指代后才写入断言；无法解析就保留疑点，不强行生成。
2. 一条原文有多个独立数值、比较维度或因果命题时分别建断言，不把整段粘贴到 `statement`。
3. `subject/predicate/object` 的方向与原文一致；`outperforms` 必须保留指标和比较对象，`causes` 不得由相关性扩写，`no_effect_on` 不得把“不显著”扩写为“完全无作用”。
4. 引文选择充分且尽量短；为条件、限定、样本和数值保留同一或额外证据锚点。引文跨块/页/表时使用 `multi_source` 和多个实际锚点。
5. 非英文断言保留原文专业术语，`quote` 始终保持原文。不要翻译证据引文来匹配断言。
6. 来源于 task.md 的补充答案、翻译或结构化字段按照任务另作审校，不作为 PDF 中不存在的论文结论。

模型响应失败时保留缺失批，重试仅针对该批；不得读取示例充当答案，不得将多批合并成难以核验的单条返回。

## 5. 审核来源元数据

审阅 `OUTPUT/sources.json`。`authors` 初始值可为几何候选而非可靠逐人姓名，需与实际首页核对。任务允许时可用原文或明确来源检索补全标题、作者、年份、版本与标识符，但最多 4 次模型请求。把审查后的完整结构存为 `WORK/nanopub/source_review.json`，其对象含 `sources` 数组，并在 `merge` 时通过 `--source-review` 指定。不得以常见论文记忆补填 DOI/ORCID；无证据字段保留 `null`/`[]` 及不确定性。

## 6. 合并、核验并生成双格式结果

```bash
python "$SKILL_DIR/scripts/nanopub_pipeline.py" merge \
  --case "$CASE" --output "$OUTPUT" --work "$WORK" \
  --source-review "$WORK/nanopub/source_review.json"

python "$SKILL_DIR/scripts/nanopub_pipeline.py" verify \
  --case "$CASE" --output "$OUTPUT" --work "$WORK"

python "$SKILL_DIR/scripts/validate_result.py" \
  --case "$CASE" --result "$OUTPUT/result.json" \
  --report "$OUTPUT/contract_validation.json"
```

若未经来源复核，可省略 `--source-review`，但必须保留相应不完整标记。`merge` 接受部分响应并输出诚实结果；`verify` 遇到合同错误或致命质量标记会返回非零，应先检查文件再修复，不可删除断言掩盖失败。

最终文件：

- `result.json`：原合同全部字段、运行状态、来源、不确定性和真实变更记录；
- `nanopubs.json`：主交付，逐断言包含七类必备内容；
- `nanopubs.trig`：从 JSON 确定性生成的 Head、Assertion、Provenance、Publication Info 四个命名图；unsupported、冲突、非原子、证据不足或方向/限定可疑的候选暂缓导出，并在 JSON 的 `trig_export` 中列明；
- `assertions.md`：可编辑断言清单；
- `evidence_map.json`：断言到证据和论文的链接；
- `sources.json`：来源与版本元数据；
- `quality_report.json`、`verification.json`、`manual_review.md`：机械检查及人工接管项；
- `run_manifest.json`：保留 PDF 抽取阶段的真实工具与运行记录。

机械指标是复核线索，不是语义准确率。任何“高精度/显著提升”结论只可由实际对照和独立语义抽检支持，不能由 `confidence=high` 代替。

## 7. 异常处置与时间收尾

| 情况 | 处置 |
|---|---|
| 扫描版无文本层 | 使用 OCR JSON 交接；不可用时保留 PNG、标注页码与接管位置。 |
| 原文不可访问或加密 | 分别设置 `cannot_determine` 或 `refused`，写明权限/密码/下载原因。 |
| 跨图表证据 | 使用多个锚点；表格增加 `table_id` 与零基 `cell{row,col}`；图注不能替代未读曲线数值。 |
| 找不到支撑 | `evidence_type=unsupported`、`confidence=unsupported`、空证据数组，进入人工清单。 |
| 证据冲突 | 双方定位进入 `conflicts`，不静默选边。 |
| 字段或元数据缺失 | `null`/空数组加具体 `field_notes` 或 `uncertainty`，不得填猜测值。 |
| 合同不明确 | 保留所有可发现字段，`partial`，说明歧义。 |
| 模型响应缺批或 JSON 错误 | 隔离并重试该批，保留缺失列表；不得把其他批复制来凑齐。 |

720 秒时停止可选优化；780 秒前完成合并、合同检查并保留最佳诚实结果。完整可复核的 `partial` 优于超出时限或删去不确定性的 `success`。

开发 self-test 与公开论文对照仅用于维护，不在正式案例运行。`docs/benchmark.md` 记录开发期结果及不利项，不能替代当前案例的语义复核。
