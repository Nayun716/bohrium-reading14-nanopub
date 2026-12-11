---
name: evidence-bound-nanopublication
description: Read real scientific PDFs, complete case-specific answers or translations, and always extract key conclusions into independently falsifiable atomic assertions with verbatim evidence, resolvable page/block/table anchors, source metadata, and machine-readable JSON/TriG. Use for Nanopublication generation, evidence-bound scientific QA, claim extraction, assertion verification, or structured scientific knowledge units. Do not use for general prose editing, unconstrained summarization, translation unrelated to a scientific source, or answers without source evidence.
---

# 自包含的科研断言与证据工作流

读取 `/input/case.json`、`task.md` 和实际科研材料，先完成原合同字段，再从任务范围内的关键结论生成 Nanopublication。原输入、任务范围和 `output_contract` 优先于本文件示例。

本 Skill 的运行资源随包提供，入口清单为 `environment/resources.yaml`。运行时不需要克隆 GitHub 仓库，也不调用旧版的 `prepare/plan/merge` 重管线。

## 不可违反的规则

- 保留 `case_id` 和全部原始合同字段；直接问题、指定翻译、解析字段不能用通用三元组替代。
- **每个案例都要检查并形成关键科学断言**。即使案例只要求问答或翻译，也不能把 `nanopublication_required=false`、空 `assertions` 或“只完成直接字段”当作默认完成路径。材料确实没有可判断断言时，保留空结果、检索范围和 `partial/cannot_determine`，不得编造。
- 一条断言只表达一个可独立判断真假的 subject–predicate–object 关系；并列结果、不同指标和因果链分别处理，保留条件、样本、模态、否定、时间和数值方向。
- `quote` 必须来自当前证据索引的原文块；页码、`block_id`、bbox、表格与单元格位置由实际材料决定。不得从文件名、领域标签或论文记忆补造内容。
- `direct` 直接陈述；`indirect` 必须有推论链；`multi_source` 至少两个共同支撑的定位；`conflicting` 保留冲突；`unsupported` 保留未支撑候选。未报告不等于命题为假。
- 来源题名、作者、年份、版本和标识符只能来自原文、文件元数据或明确检索记录；未知值写 `null` 或空数组并记录不确定性。
- 不读取其他案例、其他重复、Baseline 输出或示例作为当前答案。正式运行时无需读取 `environment/examples/`。

## 1. 建立路径并保存诚实的结果封套

```text
SKILL_DIR=/skills/weekly-skill
CASE=/input/case.json
TASK_MD=/input/task.md
WORK=/app/work
OUTPUT=/app/output
```

读取案例和原始 `output_contract`，确定指定页段、语种、问题、翻译和附加字段。尽早创建 `$OUTPUT/result.json`：

- 原合同 `properties` 中的字段全部保留；只有 `required` 列表时也保留这些字段。
- 同时保留 `case_id`、`status=partial`、`status_reason`、`input`、`document`、`sources[]`、`uncertainty[]`、`conflicts[]`、`field_notes{}`、`change_records[]`、`metrics{}` 和 `artifacts{}`。
- 原合同字段尚未完成时保持空值及具体原因，不用 `success` 占位。后续只改进当前案例的结果。

阅读 `environment/docs/field-dictionary.md` 获取运行封套和断言字段语义。

## 2. 用平台工具建立当前证据索引

使用平台提供的 PDF 文本、页面渲染和 OCR 工具读取原论文。按任务页段范围提取正文，检查双栏阅读顺序、跨页续段、表格矩阵、图注、公式编号和 OCR 置信度。图注不能替代未读曲线数值，不能从像素猜精确数据。

写 `$WORK/evidence_index.json`：

```json
{
  "schema_version": "evidence-index/v1",
  "case_id": "<current case_id>",
  "documents": [
    {
      "paper_id": "src_actual_stable_id",
      "title": "actual title or null",
      "authors": [{"name": "actual name or null", "raw_text": "actual author block", "orcid": null, "affiliation": null}],
      "year": null,
      "version": {"label": null, "type": null, "date": null},
      "identifiers": {"doi": null, "arxiv": null, "pmid": null, "orcid": []},
      "data_sources": [],
      "provenance": {"artifact": "actual-extraction.json", "source_pdf": "actual.pdf", "sha256": null, "metadata_method": "actual method"},
      "uncertainty": [],
      "blocks": [
        {
          "block_id": "p1_b001",
          "page": 1,
          "text": "actual contiguous block text",
          "bbox": [0, 0, 100, 100],
          "artifact": "actual-extraction.json",
          "source_tool": "actual pdf/OCR tool",
          "table_id": null,
          "matrix": null
        }
      ]
    }
  ]
}
```

每个 `block_id` 在论文内唯一并包含实际 PDF 页码；bbox 不可得时为 `null`，不能虚构。表格需要单元格证据时保留实际 `matrix` 和 `table_id`。SHA-256 只有实际计算后填写。索引应覆盖任务指定范围及支撑关键结论所需的相邻上下文，不必把页眉、参考文献和无关全文块都交给模型。

## 3. 先完成直接答案、翻译和异形字段

根据当前证据块填写原合同字段，不能用 Nanopublication 草稿覆盖或清空它们。

- 每个关键直接答案在 `result.sources[]` 中保留实际 `field_path`、`quote`、`page`、`block_id`、`artifact` 和必要的 bbox；译文保留对应原文块。
- 长翻译逐源块核对，不能把只翻译摘要或首段当作全文完成。无法完成的单元明确标出并保留 `partial`。
- 确未报告时，在相应 `field_notes` 写明 `not_reported`、已检索页码/块和理由；无法判断写 `cannot_determine` 及缺失证据。空字段没有解释时不能成功。
- 材料冲突进入 `conflicts[]`，同时保留双方定位，不静默选边。

## 4. 从任务范围拆解关键断言

优先处理任务指定段落，以及摘要、结果和结论中的关键科学结论。方法、引言和参考文献仅在回答任务或解释结论所需时使用。按 `environment/references/assertion-granularity.md` 与 `environment/references/evidence-sufficiency.md` 逐项审阅。

将谓词限制在 `environment/config/relation_vocab.json` 内：

- `outperforms/improves` 保留比较对象、指标和条件；`causes` 不能由相关性扩写；`no_effect_on` 不能把“不显著”扩写为“完全无作用”。
- 指代必须解析为明确实体；一个动词带多个独立数值结果时仍要拆开。
- 引文取支撑完整主客体、方向、数值和限定的最小充分连续子串。去掉必要指代或条件来缩短引文是不合格的“最小化”。
- 跨块共同支撑才使用 `multi_source`；若各片段可分别形成独立结论，应拆成多条断言。
- 不从示例或旧运行复制断言。每次响应只处理少量相关块，确保在 16384 tokens（含推理）内完成并留出最终复核余量。

写 `$WORK/nanopubs_draft.json`：

```json
{
  "case_id": "<current case_id>",
  "assertions": [
    {
      "statement": "self-contained atomic scientific claim",
      "subject": {"text": "explicit entity", "type": null, "identifier": null},
      "predicate": "controlled relation",
      "object": {"text": "explicit outcome with metric/value/comparator as needed", "type": null, "identifier": null},
      "qualifiers": {"conditions": [], "scope": null, "modality": null, "polarity": "positive", "temporality": null},
      "evidence_type": "direct",
      "evidence": [{"paper_id": "src_actual_stable_id", "block_id": "p1_b001", "quote": "exact source substring"}],
      "inference_chain": []
    }
  ]
}
```

表格证据可增加零基 `"cell":{"row":1,"col":2}`。不提供页码或 bbox，最终脚本会从当前索引写入。无可靠断言时保留空数组和具体未决原因，不为了数量补造。

## 5. 确定性绑定、合同保持与 TriG 导出

```bash
python "$SKILL_DIR/environment/scripts/finalize_nanopubs.py" \
  --case "$CASE" \
  --index "$WORK/evidence_index.json" \
  --draft "$WORK/nanopubs_draft.json" \
  --result "$OUTPUT/result.json" \
  --output "$OUTPUT"
```

脚本只执行确定性工作：回映射引文、复制真实锚点、检查表格单元格和硬字段完整性、重算来源/条件/证据敏感 ID、保留直接字段、合并来源并生成 TriG。它不进行 PDF 解析、语义拆解或科学真实性评分。

退出码：

- `0`：原合同与断言硬完整性检查通过，结果可为 `success`；仍需要 Agent 对语义完整性负责。
- `1`：已写出结果和 `verification.json`，但存在引文、锚点、重复 ID、合同字段或其他硬检查问题，状态保持 `partial`。修复真实原因，不能删除失败记录掩盖问题。
- `2`：输入或 IO 错误；检查当前案例路径和 JSON，不复制其他运行材料。

主要输出：

- `result.json`：全部原合同字段、直接答案/译文、状态、来源、不确定性和变更记录；
- `nanopubs.json`：最终断言、来源、证据、置信度依据、质量状态及 eligible/withheld IDs；
- `nanopubs.trig`：Head、Assertion、Provenance、Publication Info 四个命名图；
- `evidence_map.json`、`sources.json`、`assertions.md`：可复核证据链与可读清单；
- `quality_report.json`、`verification.json`：硬检查结果。`confidence=high` 只表示无硬完整性标记，不是科学真值概率。

## 6. 最终复核与异常处理

逐项检查原合同字段是否完成、直接答案是否仍有证据、翻译是否覆盖指定范围、关键结论是否被通用模板遗漏、TriG 是否只含未标记断言。任何显式未决、缺证据或未完成翻译均保持 `partial/cannot_determine`，不得仅因脚本返回类型正确而宣称完整成功。

| 情况 | 处置 |
|---|---|
| 扫描页无文本层 | 使用 OCR 和页面预览；无法读取时保留页码、渲染位置及不确定性。 |
| 原论文不可访问或加密 | 分别使用 `cannot_determine` 或 `refused`，写明访问/密码原因。 |
| 跨图表证据 | 使用多个真实锚点；不读曲线时不写精确数值。 |
| 无支撑或证据冲突 | 分别保留 `unsupported` 或 `conflicting`，不进入 TriG。 |
| 元数据缺失 | `null`/空数组加具体不确定性，不猜测 DOI、年份或作者。 |
| 合同不明确 | 保留发现的原字段和歧义说明，保持 `partial`。 |

优先保证直接字段和任务指定范围。720 秒时停止扩展可选断言，最迟 780 秒完成一次最终脚本与人工复核，900 秒前结束。完整可复核的 `partial` 优于超时或删去不确定性的 `success`。

最小合成调用见 `environment/examples/example_input.md` 和 `example_output.json`。`environment/scripts/self_test.py` 只用于开发维护，不在正式案例运行。
