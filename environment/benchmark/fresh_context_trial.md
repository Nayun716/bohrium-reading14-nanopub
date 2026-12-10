# v2 独立上下文打包资源试用

日期：2026-12-10。材料：独立上下文代理使用 PyMuPDF 1.28.2 新建的一页合成 PDF，不含正式案例或平台答案。

## 任务与执行

原合同只显式要求 `answer`、`translation` 和 `assertions`。代理读取 `SKILL.md`，从 `environment/scripts/` 实际执行 PDF 提取、`prepare`、当前任务范围、`plan`、直接字段 `task-complete`、当前批次响应、`merge`、第二次 `task-complete`、`verify` 和独立合同验证。`task_scope.task_quote` 来自实际任务，`nanopublication_required=true`。

实际运行标识为 `run_5e07fab9d40c4a46bea17b421cda752d`；批次/段为 `batch_001 / src_e0296ff8d4ad_p1_b004`。直接答案与中文译文证据为 `ev_d573892e9d91`；断言为 `np_557481b43329`，断言证据为 `ev_361cb88baf11`，定位到 PDF 第 1 页 `p1_b004` 及实际 bbox。

## 结果

| 检查 | 实际结果 |
|---|---|
| 原合同保持 | `answer`、`translation`、`assertions` 全部保留且非空；问答/翻译没有跳过断言。 |
| 直接字段 | `task_complete=true`；缺失、未绑定、未决、译文和绑定错误数组均为空。 |
| 合并与最终状态 | 1 条断言；合同和绑定错误为 0；`result.status=success`。 |
| 最终验证 | `verification.valid=true`；TriG/JSON 一致、四图类型、唯一 ID、任务合同、任务证据和必填范围均为 true。 |
| 独立合同 CLI | `contract_valid=true`，无 errors/warnings，`task_complete=true`。 |
| 邻近非触发 | 无科研来源的普通文本翻译依据 frontmatter 不触发。 |

主会话回读了 `result.json`、`verification.json`、`contract_validation.json` 和 `nanopubs.trig`，确认上述状态与 ID。合成 PDF 的年份来自文件实际 CreationTime，仅作为开发文档创建年份并保留限定，不冒充独立论文出版年。

## 边界

这是独立打包资源开发试用，不是宿主安装后的自动发现/Ready 测试。一个合成句子和机械完整链路不证明固定案例科学准确性、正式 Harness 成功率或平台提分。
