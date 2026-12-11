# 独立上下文打包资源试用

日期：2026-12-10。数据：打包示例的合成论文片段，不含正式案例、模型生成基准或平台隐藏材料。

## 方法

由未参与实现讨论的独立上下文代理读取 `SKILL.md` 及其指向的打包资源，在新临时工作目录中自行创建合成 `case.json`、`result.json`、`evidence_index.json` 和 `nanopubs_draft.json`，再运行实际 `finalize_nanopubs.py`。随后仅把引文终点从 5.0% 改为 6.0%，重复负例。主会话回读了正负例的结果、验证文件和 TriG。

## 结果

| 检查 | 结果 |
|---|---|
| 正例 CLI | 退出码 0；`result.status=success`，`verification.valid=true`。 |
| 原合同保持 | 直接 `answer` 与嵌套 `payload.translation` 不变；二者均有独立 `field_path` 原文证据。 |
| 证据绑定 | 断言 `np_ec6c3f24f150` 绑定 `src_synthetic_trial / p1_b004 / page 1`，原文偏移 0–102；未虚构 bbox、SHA-256、年份或标识符。 |
| TriG | 含 `#Head`、`#Assertion`、`#Provenance`、`#PublicationInfo` 四个命名图。 |
| 负例 CLI | 退出码 1；`result.status=partial`，`verification.valid=false`。 |
| 负例诚实性 | 断言 `np_65521c9b93ac` 仍在 JSON，标 `quote_mismatch`；`eligible=[]`、ID 在 `withheld`，TriG 不含 Nanopublication。直接字段仍不变。 |
| 邻近非触发 | “无来源 PDF/科学证据，仅润色段落风格”依据 frontmatter 不触发。 |

## 边界

这是**独立打包资源试用**，不是宿主全局安装后的自动发现测试，不能据此标记 `Ready`。合成任务没有执行真实 PDF 解析/OCR，也不证明固定案例科学内容准确、正式 Harness 成功或平台得分提高。
