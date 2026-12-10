# 字段字典

`case.json.output_contract` 始终优先。下表定义 `nanopubs.json` 与运行封套的稳定字段；合同字段名不同只改变映射，不删除证据链。JSON 使用 UTF-8；未知值用 `null` 或空数组，不使用 `N/A`、猜测日期或空字符串伪造已知值。

## 顶层结构

| 字段 | 类型/必填 | 含义与校验 |
|---|---|---|
| `schema_version` | string/是 | 当前为 `nanopub-evidence/v1`。 |
| `case_id` | 原输入类型/是 | 与 `case.json` 标识一致。 |
| `generated_at` | ISO 8601 datetime/是 | 本次实际导出时间；不影响断言内容 ID。 |
| `run_id` | string/是 | 当前抽取运行的随机标识；批次、响应、任务完成文件和 Nanopublication 必须一致。 |
| `source_fingerprint` | string/是 | 当前输入文档及来源哈希的确定性指纹，阻止跨输入继承结果。 |
| `assertion_id_version` | string/是 | 当前为 `source-spo-qualifiers-evidence-anchors/v2`。 |
| `assertions` | array/是 | 原子断言数组；不得用整段摘要替代单项。 |
| `trig_export` | object/是 | 列明可导出和暂缓发布的断言 ID；不合格候选留在 JSON，不进入 TriG。 |

## 断言对象

| 字段 | 类型/必填 | 含义与校验 |
|---|---|---|
| `assertion_id` | string/是 | `np_` + SHA-256 前 12 位。哈希输入含规范化 SPO、结构化限定词、限定/数值线索、来源 `paper_id`/PDF SHA-256/版本、排序证据引文及实际锚点；同一来源身份、内容与证据下重复计算保持一致。 |
| `identity_version` | string/是 | 记录上述 v2 身份规则；缺省或旧版本在审计中标记 `assertion_id_mismatch`。 |
| `statement` | string/是 | 可独立判断真假的自包含断言，保留必要条件与限定；超过 300 字符或换行超过一次标 `not_atomic`。 |
| `subject` | object/是 | `text` 为明确的实体/变量/研究对象；`type`、`identifier` 仅在有依据时填写。 |
| `predicate` | enum/是 | 必须属于 `config/relation_vocab.json`；方向与证据一致。 |
| `relation_uri` | URI/是（词表内） | 标准 RDF/SKOS/CITO URI 或自定义命名空间 URI。 |
| `object` | object/是 | 同 `subject`；定量断言的 `text` 含数值、单位与指标所需信息。 |
| `qualifiers` | object/是 | 含 `conditions[]`、`scope`、`modality`、`polarity`、`temporality`；不能用来藏匿应拆分的另一结果。 |
| `evidence_type` | enum/是 | `direct`、`indirect`、`multi_source`、`conflicting`、`unsupported`。 |
| `evidence` | array/是 | 除 `unsupported` 外至少一个证据片段；跨图表/页时允许多片段，不拼接成虚假连续引文。 |
| `source` | object/是 | 完整论文来源，字段见下表；每个断言重复携带以避免丢失上下文。 |
| `confidence` | enum/是 | `high`、`medium`、`low`、`unsupported`，仅表示证据对齐质量。 |
| `confidence_basis` | array/是 | 至少含证据类型、实体/数字覆盖、限定保留、锚点与引文、原子性判据的实际通过状态。 |
| `inference_chain` | array/是 | `indirect` 必填非空；`direct` 可为空。不得把推论写成原文观察。 |
| `provenance` | object/是 | 含来源段 `seg_id`、章节和抽取 artifact。 |
| `review_flags` | array/是 | 实际命中的受控机械标签。无标签不代表语义已被独立验证。 |
| `quality` | object/是 | `atomic`、`evidence_sufficient`、`evidence_minimal`、`anchor_resolvable`、`fields_complete`、`controlled_relation`、`requires_manual_review` 布尔值。 |

## 证据片段

| 字段 | 类型/必填 | 含义与校验 |
|---|---|---|
| `evidence_id` | string/是 | `ev_` + 对候选 ID 和实际引文的内容哈希。 |
| `candidate_id` | string/是 | 只能来自该批提供的证据池；由脚本解析。 |
| `quote` | string/除 unsupported 外必填 | 候选原文最小充分子串。排版空白与断词按映射回原始文本；模糊匹配不合格。 |
| `page` | integer/可定位时必填 | PDF 从一开始的页码，不是论文印刷页码。 |
| `block_id` | string/可定位时必填 | 对应 evidence JSONL 和结构化文档的真实块。 |
| `bbox` | number[4]/可空 | PDF 点坐标 `[left,top,right,bottom]`，左上角原点。 |
| `source_tool` | string/可空 | 实际的 `pymupdf`、`pdftotext-bbox`、OCR 工具等。 |
| `artifact` | string/是 | 来源结构化 JSON 文件名。 |
| `table_id` | string/表格适用 | 表格锚点；与 `block_id` 可相同。 |
| `cell` | object/单元格适用 | 零基 `row`、`col`；合并单元格另需检查 spans。 |
| `quote_verification` | string/是 | 记录原始子串映射成功或 `quote_mismatch`。 |
| `anchor_error` | string/可空 | 记录跨论文候选、单元格越界/不一致等实际锚点错误；致命错误使 `quality.anchor_resolvable=false` 并阻断 TriG。 |

## 来源对象

| 字段 | 类型/必填 | 含义与校验 |
|---|---|---|
| `paper_id` | string/是 | 基于来源路径与题名内容生成的内部 ID，不冒充外部标识。 |
| `title` | string/可空 | 论文题名；须可从原文或元数据回溯。 |
| `authors` | array/可空 | 每项含 `name`、`raw_text`、`orcid`、`affiliation`。初始几何候选需人工审阅；空数组不等于论文无作者。 |
| `journal`、`volume`、`pages` | 可空 | 原文或可信来源明确报告才填写。 |
| `year` | integer/可空 | 由实际元数据或文本得到；不依据 arXiv 编号反推。 |
| `version` | object/是 | `label`、`type`、`date`；预印本版本只有出现明确标记时填写。 |
| `identifiers` | object/是 | `doi`、`arxiv`、`pmid`、`orcid[]`；未发现为 `null`/空数组。 |
| `data_sources` | array/是 | 相关数据集/代码标识及其锚点；未发现为空并保留边界说明。 |
| `provenance` | object/是 | 抽取 artifact、实际源 PDF、可得时 SHA-256、元数据方法。 |
| `uncertainty` | array/是 | 具体缺失字段和原因；下游不得忽略。 |

## 运行封套与直接任务完成

`result.json` 还需 `status`、`status_reason`、`input`、`document`、`sources[]`、`uncertainty[]`、`conflicts[]`、`field_notes`、`change_records[]`、`metrics`、`artifacts`。每个 `change_records` 项含实际 `step/detail/time`。`sources` 是证据片段去重集合，完整 claim→evidence→paper 链保存在 `evidence_map.json`。`metrics.model_requests` 只有取得真实使用记录时才是整数，否则为 `null`。

`task_completion.json` 与 `result.artifacts.task_completion` 保存本例 `output_contract` 的直接字段完成情况：

- `bindings[]`：每个绑定含 `binding_id`、覆盖的 `field_paths[]`、实际候选、引文、页/块/bbox 和回映射状态；嵌套路径用字符串与数组下标组成。
- `reference_checks[]`：`$evidence_ref` 等占位符展开后的路径与期望对象，最终 verify 会重新比较，发现改写即失败。
- `translation_units[]`：源证据绑定、目标字段路径和实际译文；`[UNTRANSLATED]` 或 `status=untranslated` 必须有原因并保持 `partial`。
- `negative_results[]`：`not_reported` 必须给出实际候选/页码检索范围；`not_applicable`、`cannot_determine` 必须说明理由，目标值保持为空。`cannot_determine` 同时进入 `unresolved_fields`，最终状态保持 `partial`。
- `missing_fields`、`unbound_fields`、`unresolved_fields`、`translation_errors`、`binding_errors`、`reference_errors`：由持久化结果重新计算，不能由模型写一个 `complete=true` 覆盖。

`contract_validation.json` 只验证原合同结构与显式空值说明。`verification.json` 进一步检查任务证据、当前运行、断言质量和 TriG/JSON 一致性；只有这些检查与 `result.status=success` 一致时，才可把结果称为完整成功。

置信度规则：`high` 要求直接/多源证据、无机械标记且实体数字覆盖通过；`medium` 用于直接证据的可审查缺口或有完整链的间接证据；`low` 用于致命锚点/字段问题、方向疑点、冲突或弱间接链；`unsupported` 仅用于未被材料支撑的候选断言。此等级不是统计校准概率。
