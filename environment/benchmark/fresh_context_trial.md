# Hybrid 独立上下文打包资源试用

日期：2026-12-11。独立上下文代理只读取本包说明和脚本，自行新建合成案例、证据索引、直接字段、任务账本和断言草稿；不含正式案例、先前试用答案或平台隐藏材料。共 23/23 项检查通过。

## 正常路径

合同要求 `answer`、`translation` 和 `assertions`。合成源块明确含题名、作者、年份及 Method H 在锁定基线下将误差从 9.0% 降至 6.0% 的句子。回答与中文译文分别用 `field_path=['answer']` 和 `['translation']` 绑定同一真实块。

最终脚本退出 0，`verification.valid=true`，`result.status=success`；直接答案和译文保持不变，两个 `direct_field_bindings` 均无 flags，`direct_binding_errors=[]`。断言 ID 为 `np_1457ede2651a`，证据 ID 为 `ev_124aee780e0ce4d5`，候选 ID 为 `cand_ea3d3a4965e89de7`；TriG 含 Head、Assertion、Provenance、PublicationInfo 四图。

## 有意义负例

| 负例 | 实际结果 |
|---|---|
| `direct` 的 `evidence=[]` | 退出 1；`missing_evidence`；置信度 `low`；断言 `np_0e4a4d9e7074` 保留在 JSON 但不生成 Nanopublication TriG。 |
| 原状态为 `cannot_determine` | 退出 1；`verification.valid=false`；原状态及具体来源可用性未决原因逐字保持，不改写为成功。 |
| 篡改答案绑定的引文 | 退出 1；`direct_binding_errors` 包含答案路径的 `quote_mismatch`；答案字段不变。 |

主会话回读了正常验证文件、空证据验证文件和 `cannot_determine` 结果，确认上述状态及 ID。

## 资源与适用边界

公开 QUOTE-ONLY 样例为 20 条，17 eligible、3 个 `not_minimal` withheld；没有读取历史标注并冒充新语义复核。manifest 为 17 项块式 YAML，路径全部存在，包内无本机绝对路径。无科研来源的普通文本翻译依据 frontmatter 不触发。

这是独立打包资源开发试用，不是宿主安装后的自动发现/Ready 测试。合成机械检查不证明固定案例科学准确性、效率、正式 Harness 成功率或平台提分。
