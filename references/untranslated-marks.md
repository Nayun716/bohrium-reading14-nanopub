# 无法判定和人工接管标记

本题以结构化状态为主，不在科学事实中混入不可读占位符号。统一约定如下：

| 表示 | 使用范围 | 必须附带的信息 |
|---|---|---|
| `evidence_type=unsupported` | 有候选断言，但材料中未找到可接受证据。 | 空 `evidence`、`confidence=unsupported`、来源段和 `manual_review.md` 条目。 |
| `evidence_type=conflicting` | 两个或多个材料片段冲突。 | 双方锚点与 `result.conflicts`；不得静默选择。 |
| `[NEEDS_REVIEW]` | 任务另需翻译/自由文本回答时，存在具体术语、指代或证据疑点。 | 所在字段、页/块、疑点与人工接管位置。 |
| `[UNTRANSLATED: <原因>]` | 任务要求翻译但某段未形成可通过核验的译文。 | `seg_id`、页/块和原因；原始未核验输出隔离保存。 |
| `cannot_determine` | 当前材料整体不足以回答。 | 已检查材料、缺失内容与访问范围。 |
| `refused` | 有具体访问屏障，如加密 PDF 未提供密码。 | 屏障和所需合法凭据；不声称不存在该论文。 |

`null` 与空数组只表示未取得/未识别，不能表示证明了“无”。字段级缺失另写 `field_notes` 或 `uncertainty`，保留人工接管位置。
