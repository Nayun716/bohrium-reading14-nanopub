# 方法与序列化映射

## 分层方法

流程把 PDF 解析、直接任务完成和通用断言质量分开记录：

1. **证据索引**：`pdf_evidence.py` 保留页面、块、bbox、表格矩阵、OCR 来源及原始字符，先落盘最小合同结果和逐页 checkpoint。明确数字页码可来自 case 或 task.md；作者几何候选不得吞掉多句正文。
2. **候选与任务范围**：`nanopub_pipeline.py prepare` 生成通用候选、来源元数据和覆盖阅读顺序块的 `task_evidence.json`。模型用实际 task 引文声明 `task_scope.json`；`plan` 校验必填页和候选是否真实存在。
3. **直接合同字段**：模型先填写本例答案、指定翻译和异形字段，以当前源块作为绑定。脚本回映射引文、展开证据引用、检查嵌套路径、翻译单元和负向检索范围。只要求问答/翻译时可明确 `nanopublication_required=false`。
4. **受约束断言处理**：任务需要 Nanopublication 时，模型仅进行断言拆解、关系映射和最小证据选择。它只能选择当前批次的 `candidate_id`，不能生成页码或 bbox；每个响应携带当前 `run_id` 并覆盖本批全部 `seg_id`。
5. **确定性核验与导出**：引文映射、来源/条件敏感 ID、去重、字段、单元格、机械质量、合同验证、任务证据复核、Markdown、TriG 与证据映射由脚本完成。模型不能修改校验器或以自我声明替代检查。

## 断言 ID 与去重

当前身份版本为 `source-spo-qualifiers-evidence-anchors/v2`。SHA-256 输入包括：

- 规范化 subject、predicate、object；
- 结构化 qualifiers，以及 statement/qualifiers 中检测到的限定线索和数值线索；
- 来源 `paper_id`、PDF SHA-256 和版本标签；
- 排序后的规范化证据引文；
- 排序后的实际锚点，包括候选、论文、页、块、bbox、artifact、表格、单元格和提取工具。

哈希截取前 12 位并加 `np_`，不包含运行时间。相同来源身份、三元组、限定和证据下重述可合并；`in vitro` 与 `in vivo`、不同论文或不同实际锚点不再因 SPO 和引文相同而静默合并。去重键还包含 `evidence_type`；若不同证据模式形成重复断言 ID，验证会显式失败，而不是隐藏冲突。

12 位截断内容哈希降低重复率但不保证全球唯一，也不是受信任注册机构标识。`paper_id` 是运行内来源身份，不应脱离 PDF 哈希和来源链解释为全局论文标识。

## 原子率与证据指标

判据与阈值分别在 `references/assertion-granularity.md`、`references/evidence-sufficiency.md`。原子率、证据充分率、最小率、锚点可解析率、字段完备率及受控关系率均由脚本计算。锚点检查包括跨论文候选、引文回映射、表格单元格边界和单元格文本；关键实体检查支持含下划线的全大写标识符。

这些指标衡量输出是否符合已编码规则，不等同于独立语义准确率。合成测试中的全通过只说明该夹具通过机械门控。独立语义复核必须保留判断理由和抽选方法，并标明人类或 Agent 审查；定向小样本只报告实际通过数，不估计平台准确率。

## JSON → TriG 映射

| JSON | TriG |
|---|---|
| 一条 assertion | `urn:nanopub:<assertion_id>` Nanopublication。 |
| Nanopublication 三层结构 | 显式 `Head` 图连接 `Assertion`、`Provenance`、`Publication Info`，四图分别使用 `:head`、`:assertion`、`:provenance`、`:pubinfo`。 |
| `subject.text` | 由内容哈希生成的 `urn:nanopub-evidence:subject:<hash>`，标签写入 Provenance。 |
| `predicate` / `relation_uri` | RDF/SKOS/CITO 标准 URI 或自定义关系 URI。 |
| `object.text` | 定量/文本客体为 RDF literal；`is_a/broader_than/narrower_than/supports/refutes/cites` 的客体使用资源 URI。 |
| `evidence[]` | Provenance 图中 `npe:hasEvidence`；证据节点带 `prov:value` 原文引文与 JSON 定位 literal。 |
| `source.identifiers.doi` | `https://doi.org/<doi>` 来源资源；无 DOI 时使用内部 paper URN。 |
| `generated_at` | Publication Info 图的 `dcterms:created`，类型为 `xsd:dateTime`。 |
| 管线 | `prov:wasAttributedTo <urn:nanopub-evidence:agent:assertion-pipeline>`。 |

TriG 由 JSON 确定性生成，模型不参与序列化。只有具有证据、原子性与证据充分性检查通过、锚点/字段/受控关系完整且没有方向疑点或限定缺失的断言进入 TriG；断言 ID 不一致或 `indirect` 缺少推论链也会阻断导出。`unsupported`、`conflicting` 及其他不合格候选保留在 JSON，并列入 `trig_export.withheld_assertion_ids`。最终 verify 重新生成预期 TriG，与落盘文件逐字比较，同时检查断言 ID 唯一性；完整验证通过还要求最终 `result.status=success`。

当前导出提供 Nanopublication 图结构和来源链，未进行 trusty URI 签名、注册发布、权威本体推理或外部可信时间戳登记，因此不能称为已在 Nanopublication 网络发布的签名纳米出版物。

## 运行时限制

PDF 抽取默认内部上限 120 秒，通用断言阶段投影上限 360 秒；进入计划前的耗时单独记录，不重复扣减。720 秒停止可选优化，780 秒形成首个完整可核验结果，900 秒前结束。

模型请求上限按任务范围与直接字段 12、断言批次 32、证据复核 6、来源补全 4、重试及收尾 10 分配，总计 64。断言批次源文 ≤6000 字符、1–8 段；字符 ×2.5 + 模板开销估计输出，限制 12000 tokens，低于 16384 含推理总响应上限。该估算是规划启发式，不是观测 token 或时延。计划覆盖不足必须保留 `partial` 和排除清单。

内部准备、任务绑定、合并和 TriG 核验只用标准库；PDF 抽取优先 PyMuPDF，缺失时使用 Poppler `pdftotext -bbox-layout`，OCR 可用平台工具或 Tesseract。没有真实模型使用日志时 `model_requests=null`，不从批次数推断实际请求数。
