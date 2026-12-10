# 方法与序列化映射

## 分层方法

流程分为四层，避免把 PDF 解析质量与断言质量混为一个变量：

1. **证据索引**：`pdf_evidence.py` 保留页面、块、bbox、表格矩阵、OCR 来源及原始字符。脚本先落盘最小合同结果和逐页 checkpoint。
2. **确定性规划**：`nanopub_pipeline.py prepare/plan` 过滤题名、作者、单位、孤立场标题、参考文献与过短文本；按章节优先级与超限投影收缩范围。每批包含实际候选和证据池，不包含论文答案。
3. **受约束语义处理**：模型仅进行断言拆解、关系映射和最小证据选择。它只能选择给定 `candidate_id`，不能生成页码或 bbox。
4. **确定性核验与导出**：引文映射、ID、去重、字段、机械质量、合同验证、Markdown、TriG 与证据映射由脚本完成。模型不做自我审校，也不能修改校验器。

## 断言 ID 与去重

规范化三元组和排序后的证据引文进入 SHA-256，截取前 12 位并加 `np_`。ID 不含运行时间，主谓宾或证据变化会改变 ID；限定词不在指定哈希输入中，因此修改限定词后还需比较质量报告，不能只比较 ID。同内容重复得到相同 ID；合并记录保存替代表述及 `duplicate_merged`。内容哈希降低重复率但不保证全球唯一，12 位截断冲突需人工处理，不能把它当作受信任注册机构标识。

## 原子率与证据指标

判据与阈值分别在 `references/assertion-granularity.md`、`references/evidence-sufficiency.md`。原子率、证据充分率、最小率、锚点可解析率、字段完备率及受控关系率均由脚本计算；这些指标可复核“输出是否符合规则”，不等同于独立语义准确率。独立语义复核必须保留判断理由和抽选方法，并标明人类或 Agent 审查；定向小样本只报告实际通过数，不估计平台准确率。

## JSON → TriG 映射

| JSON | TriG |
|---|---|
| 一条 assertion | `urn:nanopub:<assertion_id>` Nanopublication。 |
| Nanopublication 三层结构 | 显式 `Head` 图连接 `Assertion`、`Provenance`、`Publication Info`，四图分别使用 `:head`、`:assertion`、`:provenance`、`:pubinfo`。 |
| `subject.text` | 由内容哈希生成的 `urn:nanopub-evidence:subject:<hash>`，标签写入 Provenance。 |
| `predicate` / `relation_uri` | RDF/SKOS/CITO 标准 URI 或自定义关系 URI。 |
| `object.text` | 定量/文本客体为 RDF literal；`is_a/broader_than/narrower_than/supports/refutes/cites` 的客体使用资源 URI 以满足标准关系的 RDF 形式。 |
| `evidence[]` | Provenance 图中 `npe:hasEvidence`；证据节点带 `prov:value` 原文引文与 JSON 定位 literal。 |
| `source.identifiers.doi` | `https://doi.org/<doi>` 来源资源；无 DOI 时使用内部 paper URN。 |
| `generated_at` | Publication Info 图的 `dcterms:created`，类型为 `xsd:dateTime`。 |
| 管线 | `prov:wasAttributedTo <urn:nanopub-evidence:agent:assertion-pipeline>`。 |

TriG 由 JSON 确定性生成，模型不参与序列化。只有具有证据、原子性与证据充分性检查通过、锚点/字段/受控关系完整且没有方向疑点或限定缺失的断言进入 TriG；`unsupported`、`conflicting` 及其他不合格候选保留在 JSON 供复核，并在 `nanopubs.json.trig_export.withheld_assertion_ids` 中列明。当前导出提供 Nanopublication 的图结构和来源链，未进行 trusty URI 签名、注册发布、权威本体推理或外部可信时间戳登记，因此不能称为已在 Nanopublication 网络发布的签名纳米出版物。

## 运行时限制

默认模型预算：断言批次 ≤40、证据复核 ≤10、来源补全 ≤4、失败重试及收尾 ≥10，合计不超过 64。批次源文默认 ≤6000 字符、1–8 段；字符 ×2.5 + 模板开销估计输出，限制 12000 tokens，低于 16384 含推理总响应上限。计划覆盖不足必须保留 `partial` 和排除清单。内部准备/合并只用标准库；PDF 抽取优先 PyMuPDF，缺失时使用 Poppler `pdftotext -bbox-layout`，OCR 可用平台工具或 Tesseract。
