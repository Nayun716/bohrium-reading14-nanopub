# 证据最小充分性与定位

“充分”判断证据能否支撑整条断言；“最小”排除不必要句子与块。两项独立记录，不能因引文短就跳过支撑检查，也不能因引文长就默认充分。

## 确定性检查

| 判据 | 实现 | 不合规标记 |
|---|---|---|
| 锚点存在 | `paper_id + block_id` 必须来自当前案例证据索引，页码/bbox/工具由脚本从该索引复制 | `unresolvable_anchor` |
| 引文真实 | 将模型引文按排版空白/断行连词规则映射回候选原始子串；不做语义近似替换 | `quote_mismatch` |
| 长度 | 规整空白后引文不超过 300 字符；这只是保守上限，不证明语义最小性 | `not_minimal` |
| 推论链 | `indirect` 必须给出逐步关系 | `indirect_without_chain` |
| 版本链 | 每个证据连接 `source.paper_id`，其版本、标识、来源文件及 SHA-256 可得性均保留 | 保留来源 `uncertainty`，未知值不补造 |

关键实体、数字、关系释义和冗余句由 Agent 逐条语义复核：数值、缩写、含数字名称及英文实体必须在证据中得到支撑；中文转述、同义术语和词形变化不能依赖机械 token 检查。受控关系 cue 未出现不等于证据不支持，cue 命中也不证明主体方向正确。多句引文应删去与断言无关的句子，但最终脚本只执行 300 字符上限，不自动判定冗余或 `insufficient_evidence`。

## 直接证据与间接证据

- `direct`：引文直接陈述与断言相同的关系，必要限定在引文或其他绑定片段中。
- `indirect`：断言需要计算、单位转换、跨句推理或解释；`inference_chain` 写明每步输入及理由，不使用无法复算的常识跳跃。
- `multi_source`：多个原文片段/表单元格共同支撑；每个片段独立定位。
- `conflicting`：材料内或材料间证据冲突，双方进入 `conflicts`，置信度不得为 high。
- `unsupported`：候选断言未获得接受引文，证据数组为空。它是显式未决状态，不是论文已经证明命题为假。

## 锚点与表格

正文使用 `page + block_id + artifact + bbox + source_tool + quote`；页码从 1 开始且指 PDF 页。表格加 `table_id`，必要时加零基 `cell:{row,col}`；合并格需要结构化文档中的 spans 和页面预览复核。图中可读 caption 可作证据，像素曲线的目测估计不能写成精确数值。OCR 引文必须保留 OCR 来源和低置信度提示。

## 去重规则

断言 ID 使用 `source-spo-qualifiers-evidence-anchors/v2`：哈希输入包括规范化 subject/predicate/object、结构化限定、数值线索、来源论文/PDF SHA-256/版本、排序后的规范化引文和实际锚点。重复 ID 不静默合并，相关断言标记 `duplicate_assertion_id` 并暂缓 TriG。论文版本放在 `source.version`，不能因版本不同伪造新的科学事实。
