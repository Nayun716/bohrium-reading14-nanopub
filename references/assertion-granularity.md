# 断言粒度判据

目标是每条记录可单独判定真或假，同时保留使其成立的条件。机械规则负责发现疑点，不能代替语义审阅。

## 必备判据

| 判据 | 可复现检查 | 标记 | 处置 |
|---|---|---|---|
| 单一三元组 | 必须有非空 `subject.text`、`predicate`、`object.text`，关系属于受控词表 | `missing_required_field`、`relation_not_controlled` | 修正主体/客体/关系，不增加一个数组塞入多个独立结果。 |
| 可独立判断 | 不以未解释的 `this/it/they/上述/该方法` 等开头或指代核心对象 | `unresolved_reference` | 从同段解析为明确实体；无法解析则不生成事实断言。 |
| 避免整段复制 | `statement` 为空、超过 300 字符或含多行 | `not_atomic` | 回到原文拆分，不能截掉条件来缩短。 |
| 拆分并列结果 | 分号、因果连接、多个独立谓词或并列结果触发复合句检查 | `too_broad` | 每个可独立为假的比较、数值或因果关系单列。 |
| 保留限定与否定 | 对证据引文与断言扫描 not/no/never、only、at least/most、约数、显著性、may/could/suggest、in vitro/in vivo、条件从句等 | `missing_qualifier` | 限定可进入 `statement` 或相应 `qualifiers` 子字段；必须可机器检查。 |
| 因果与相关分开 | `causes` 需要因果依据；相关只使用 `correlates_with/is_associated_with` | 人工语义审核，方向异常标 `direction_suspect` | 不由共现或相关自动升级成因果。 |
| 比较关系完整 | `outperforms/improves` 保留比较指标、对象与条件 | 词表要求 + 人工语义审核 | 缺比较对象或维度时缩窄、标疑点或不生成。 |
| 无作用边界 | “无统计显著影响”不能改写成“完全无作用” | `missing_qualifier` 或人工审核 | 保留实验和统计范围。 |

“句子只有一个谓语”不是充分条件：一个动词可带多个独立数值结果，一个名词化结构也可含因果关系。`too_broad` 的文本启发式不免检；同样，未命中也不证明原子性。20 条公开论文样例提供正反例和人工核验意见，但不作为固定案例模板。

## 对比与数值方向

- `outperforms(A,B)` 的证据必须支持 A 是指定指标上更优的一方；不能把 B 的数值写入 A。
- `reduces/increases` 的对象、比较基线和方向必须同时保留。当前脚本在谓词与证据出现反向词时加 `direction_suspect`，不会自动改写方向。
- `measured_as` 的数值与单位必须在 bound quote 中出现。数字 token 缺失标 `insufficient_evidence`。
- 上下标或 PDF 连字异常要回到页面预览；公式 LaTeX 不从乱码猜测。

## 指代与跨块关系

仅在同一输入段及其提供的上下文可消解时替换代词。跨页/跨块共同支撑一条断言时使用 `multi_source`，每块独立保留定位。若去掉任一片段仍完全支撑，则删除冗余片段；若各自只支持一部分且可独立判断，应拆为多条断言。
