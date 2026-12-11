# 字段字典

`case.json.output_contract` 始终优先。所有 JSON 使用 UTF-8；未知值用 `null` 或空数组，并在 `uncertainty`/`field_notes` 中记录具体原因。不能用 `N/A`、猜测日期或空字符串伪造已知值。

## 1. 证据索引 `evidence_index.json`

| 字段 | 含义与校验 |
|---|---|
| `schema_version` | 固定为 `evidence-index/v1`。 |
| `case_id` | 必须与当前 `case.json` 完全一致，防止跨案例索引混用。 |
| `documents[]` | 当前案例实际使用的论文；`paper_id` 唯一，`blocks[]` 为实际提取块。 |
| `blocks[].block_id` | 论文内唯一，建议包含真实 PDF 页码，如 `p3_b002`。 |
| `blocks[].page` | 从 1 开始的 PDF 页码，不是论文印刷页码。 |
| `blocks[].text` | 实际连续原文块；引文回映射以它为唯一依据。 |
| `blocks[].bbox` | 实际 PDF 点坐标 `[left,top,right,bottom]`；不可得为 `null`。 |
| `blocks[].artifact/source_tool` | 实际提取文件和 PDF/OCR 工具。 |
| `blocks[].table_id/matrix` | 表格标识与实际二维文本矩阵；没有表格时为 `null`。 |

文档级来源字段与最终 `source` 一致，见第 4 节。只有实际计算才写 PDF SHA-256。

## 2. 最终 `nanopubs.json`

| 字段 | 类型/必填 | 含义 |
|---|---|---|
| `schema_version` | string/是 | 当前为 `nanopub-evidence/v1`。 |
| `case_id` | 原输入类型/是 | 与当前案例一致。 |
| `generated_at` | ISO 8601 datetime/是 | 本次实际导出时间，不参与断言 ID。 |
| `assertion_id_version` | string/是 | 当前为 `source-spo-qualifiers-evidence-anchors/v2`。 |
| `assertions` | array/是 | 原子断言数组，不能用整段摘要代替。 |
| `trig_export` | object/是 | `eligible`、`withheld` 和导出策略；所有未决记录仍留在 JSON。 |

## 3. 断言对象

| 字段 | 类型/必填 | 含义与校验 |
|---|---|---|
| `assertion_id` | string/是 | `np_` + SHA-256 前 12 位；由最终脚本重算，草稿 ID 不被信任。 |
| `assertion_id_version` | string/是 | 记录身份规则版本。 |
| `statement` | string/是 | 可独立判断真假的自包含断言，保留必要条件和限定；超过 300 字符或换行超过一次标 `not_atomic`。 |
| `subject` | object/是 | `text` 为明确实体、变量或研究对象；`type`、`identifier` 只有有依据时填写，允许 `null`。 |
| `predicate` | enum/是 | 必须属于 `environment/config/relation_vocab.json`，方向与证据一致。 |
| `relation_uri` | URI/是 | 由脚本从受控词表解析的标准 URI 或自定义命名空间 URI。 |
| `object` | object/是 | 同 `subject`；定量断言的 `text` 包含必要数值、单位、指标和比较信息。 |
| `qualifiers` | object/是 | `conditions[]`、`scope`、`modality`、`polarity`、`temporality`；参与 ID，不用于藏匿另一独立结果。 |
| `evidence_type` | enum/是 | `direct`、`indirect`、`multi_source`、`conflicting`、`unsupported`。 |
| `evidence` | array/是 | 除 `unsupported` 外至少一个片段；`multi_source` 至少两个；每个片段独立定位。 |
| `source` | object/单论文 | 当前论文完整来源。 |
| `sources` | array/是 | 该断言涉及的去重论文来源；跨论文共同支撑时保留多个。 |
| `confidence` | enum/是 | `high`、`medium`、`low`、`unsupported`，只表示硬证据对齐状态。 |
| `confidence_basis` | array/是 | 包含 `criterion`、`passed`、`detail`，明确不构成科学真实性校准。 |
| `inference_chain` | array/是 | `indirect` 必填非空；`direct` 可为空。 |
| `flags` | array/是 | 实际硬检查标记；有标记的断言不进入 TriG。 |
| `quality` | object/是 | `atomic`、`evidence_sufficient`、`evidence_minimal`、`anchor_resolvable`、`fields_complete`、`controlled_relation`、`requires_manual_review`。 |

硬标记包括 `missing_required_field`、`missing_evidence`、`conflict_missing_side`、`relation_not_controlled`、`unresolvable_anchor`、`quote_mismatch`、`unverified_cell`、`cell_quote_mismatch`、`indirect_without_chain`、`evidence_type_mismatch`、`not_atomic`、`not_minimal`、`duplicate_assertion_id`、`unsupported` 和 `conflicting`。`direct/indirect` 必须有证据，`conflicting` 至少保留两个片段；只有无标记且 `quality.evidence_sufficient=true` 的断言进入 TriG。脚本没有检查不等于语义已经独立验证。

## 4. 证据片段

| 字段 | 类型/必填 | 含义与校验 |
|---|---|---|
| `evidence_id` | string/是 | 对论文、块、规范化引文和单元格的内容哈希。 |
| `candidate_id` | string/是 | 由当前 `paper_id + block_id` 确定性生成。 |
| `paper_id` | string/是 | 当前证据索引中的论文；单论文草稿可省略，由脚本补全。 |
| `block_id` | string/是 | 当前证据索引中的实际块。 |
| `quote` | string/除 unsupported 外必填 | 原文最小充分子串；允许排版空白和断行连字映射，不允许语义近似替换。 |
| `normalized_quote` | string/是 | 用于长度、ID 和复核的排版归一化引文。 |
| `page`、`bbox`、`artifact`、`source_tool`、`table_id` | 可空 | 只能由最终脚本从索引复制，不能由草稿自行填写。 |
| `cell` | object/表格适用 | 零基 `row`、`col`；脚本检查矩阵边界和单元格文本。 |
| `raw_offsets` | object/可空 | 引文在原始块文本中的起止偏移；失败为 `null`。 |
| `normalization` | string/可空 | 实际使用的空白折叠或断行连字映射。 |

## 5. 来源对象

| 字段 | 含义 |
|---|---|
| `paper_id` | 基于当前材料生成的内部 ID，不冒充外部标识。 |
| `title` | 原文或元数据明确给出的题名；未发现为 `null`。 |
| `authors` | 每项含 `name`、`raw_text`、`orcid`、`affiliation`；空数组不表示论文无作者。 |
| `year` | 只有实际元数据或原文明确报告才填写。 |
| `version` | `label`、`type`、`date`；没有明确版本证据时为 `null`。 |
| `identifiers` | `doi`、`arxiv`、`pmid`、`orcid[]`；不依据编号模式反推未知信息。 |
| `data_sources` | 实际发现的数据集、代码或补充材料及其定位；未发现为空。 |
| `provenance` | `artifact`、逻辑相对 `source_pdf`、实际 `sha256`、`metadata_method`；有证据时增加 `title_block_id`、`author_block_ids`、`identifier_block_ids`、`public_url`、`retrieved_at`。 |
| `uncertainty` | 具体缺失字段及原因，下游不得忽略。 |

## 6. 运行封套 `result.json`

除原合同字段外，保留 `status`、`status_reason`、`input`、`document`、`sources[]`、`uncertainty[]`、`conflicts[]`、`field_notes{}`、`change_records[]`、`metrics{}` 和 `artifacts{}`。

最终脚本只更新合同中已有的 `assertions`/`nanopublications`/`nanopubs`/`claims`、`triples` 或 `knowledgegraph` 字段，合并证据来源并追加真实变更记录，不重置直接答案、翻译或嵌套字段。合同字段全部存在、类型和嵌套必填项通过、直接绑定及断言硬检查通过时才可为 `success`。

必填空字段只能由结构化 `field_notes` 解释：`not_applicable` 需非空理由；`not_reported` 需理由及含非空 `pages`、`block_ids` 或 `candidate_ids` 的 `searched_scope`。任意字符串、`answered/translated` 空值、`pending/untranslated/unresolved/cannot_determine` 或空检索范围均不能豁免。原 `refused` 和 `cannot_determine` 状态及 `status_reason` 保持不变，不会被提升为成功。

`task_completion.json` 记录 `direct_fields[].field_path/status/bindings`、按源块覆盖的 `translation_units[]`、`negative_results[]` 和 `unresolved[]`。`result.sources[]` 中带 `field_path` 的绑定由脚本解析当前字段并核验实际引文/锚点；未提供绑定的字段覆盖由 Agent 对账本负责，不能由脚本假定为完整。

`verification.json` 记录合同错误、直接字段保持错误、`direct_field_bindings`、`direct_binding_errors`、断言标记和重复 ID。合成测试只证明这些确定性行为，不证明固定案例的科学内容正确。
