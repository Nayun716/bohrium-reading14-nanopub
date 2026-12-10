# 证据最小充分性与定位

“充分”判断证据能否支撑整条断言；“最小”排除不必要句子与块。两项独立记录，不能因引文短就跳过支撑检查，也不能因引文长就默认充分。

## 确定性检查

| 判据 | 实现 | 不合规标记 |
|---|---|---|
| 锚点存在 | `candidate_id` 必须来自当前批次证据池，页码/块号来自该候选 | `unresolvable_anchor` |
| 引文真实 | 将模型引文按排版空白/断行连词规则映射回候选原始子串；不做语义近似替换 | `quote_mismatch` |
| 关键实体与数字覆盖 | 检查断言中的数值、缩写、含数字名称和英文大写实体 token | `insufficient_evidence` |
| 关系释义 | 检查受控关系词或其显性 cue；未命中进入 `relation_cue_not_matched` 人工复核，不自动判错 | 复核记录，不强行修改原文 |
| 长度 | 规整空白后引文不超过 300 字符 | `not_minimal` |
| 冗余句 | 多句引文中出现与断言没有词项重叠的句子，标记复核 | `not_minimal` |
| 推论链 | `indirect` 必须给出逐步关系 | `indirect_without_chain` |
| 版本链 | 每个证据连接 `source.paper_id`，其版本、标识、来源文件及 SHA-256 可得性均保留 | `source_missing` 或来源 `metadata_incomplete` |

关键实体检查是保守的字符串规则：中文转述、同义术语、小写普通名词和词形变化可能未被证明，须由 Agent 或人工继续语义审核。`relation_cue_not_matched` 不等于证据不支持；通过 cue 检查也不等于主体方向正确。

## 直接证据与间接证据

- `direct`：引文直接陈述与断言相同的关系，必要限定在引文或其他绑定片段中。
- `indirect`：断言需要计算、单位转换、跨句推理或解释；`inference_chain` 写明每步输入及理由，不使用无法复算的常识跳跃。
- `multi_source`：多个原文片段/表单元格共同支撑；每个片段独立定位。
- `conflicting`：材料内或材料间证据冲突，双方进入 `conflicts`，置信度不得为 high。
- `unsupported`：候选断言未获得接受引文，证据数组为空。它是显式未决状态，不是论文已经证明命题为假。

## 锚点与表格

正文使用 `page + block_id + artifact + bbox + source_tool + quote`；页码从 1 开始且指 PDF 页。表格加 `table_id`，必要时加零基 `cell:{row,col}`；合并格需要结构化文档中的 spans 和页面预览复核。图中可读 caption 可作证据，像素曲线的目测估计不能写成精确数值。OCR 引文必须保留 OCR 来源和低置信度提示。

## 去重规则

断言 ID 的哈希输入是规范化 subject/predicate/object 与排序后的引文。完全相同的关系和引文重复出现时，保留一条并记录 `duplicate_merged`、替代表述和多来源信息。相同三元组但引文不同不自动合并，因为证据强度可能不同。论文版本放在 `source.version`，不能因版本不同伪造新的科学事实。
