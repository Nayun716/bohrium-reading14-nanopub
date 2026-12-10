# v3 独立上下文打包资源试用

日期：2026-12-10。材料：独立上下文代理新建的合成一页 PDF，不含正式案例、平台答案或先前试用的预写回答。

## 初次失败与保留

首次运行 `run_50d76b45a90d4baa8ffd977a0455db7e` 的合成 PDF 没有年份，触发 `metadata_incomplete` 机械人工复核门控；`verify` 返回 1，`verification.valid=false`，`result.status=partial`。没有猜测元数据或删除该门控。代理另建明确印有 `Synthetic publication year 2026.` 的合成 PDF，在独立目录从头重跑。该结果说明元数据缺失会阻断成功状态，不表示正式案例准确率。

## 最终干净运行

原合同要求 `answer`、`translation` 和 `assertions`。代理读取 v3 `SKILL.md`，从 `environment/scripts/` 实际执行 PDF 提取、`prepare`、当前任务范围、`plan`、直接字段 `task-complete`、当前批次响应、`merge`、第二次 `task-complete`、`verify` 和独立合同验证。`task_scope.task_quote` 来自实际任务，`nanopublication_required=true`。

最终运行标识为 `run_1528b28bdfae4e83a3a17ccdc03a76ce`；批次/段为 `batch_001 / src_c495be0ce813_p1_b005`。直接答案与中文译文证据为 `ev_e714bb4cc8bc`；断言为 `np_f41e9ab03b18`，断言证据为 `ev_c133b1a82e2d`，定位到 PDF 第 1 页 `p1_b005` 及实际 bbox。

| 检查 | 实际结果 |
|---|---|
| 原合同保持 | `answer`、`translation`、`assertions` 全部保留且非空；问答/翻译没有跳过断言。 |
| 直接字段 | `task_complete=true`；缺失、未绑定、未决、译文和绑定错误数组均为空。 |
| 合并与最终状态 | 1 条断言；合同和绑定错误为 0；`result.status=success`。 |
| 最终验证 | `verification.valid=true`；TriG/JSON 一致、四图类型、唯一 ID、任务合同、任务证据和必填范围均为 true。 |
| 独立合同 CLI | `contract_valid=true`，无 errors/warnings，`task_complete=true`。 |
| 资源清单 | 块式 YAML；23 项路径全部存在；manifest 和包内文本未发现本机绝对路径。 |
| 邻近非触发 | 无科研来源的普通文本翻译依据 frontmatter 不触发。 |

主会话回读了最终 `verification.json`、`contract_validation.json` 和 `nanopubs.trig`，确认上述状态与 ID。环境未安装 `rdflib`，因此没有声称完成独立 RDF 解析；四图文本审计和随包 TriG/JSON 一致性检查通过。

## 边界

这是独立打包资源开发试用，不是宿主安装后的自动发现/Ready 测试。一个合成句子和机械完整链路不证明固定案例科学准确性、正式 Harness 成功率、verifier 故障已消除或平台提分。
