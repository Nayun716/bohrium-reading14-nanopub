# SUBMISSION

## 好任务

科研阅读的实际交付往往同时包含两类要求：一是回答本例问题、翻译指定内容或填写特定结构；二是把关键结论整理为可复核、可机器读取的知识单元。只生成一组通用三元组，可能遗漏原合同字段；只给出一段答案，又难以逐条检查主体、关系、限定条件和原文位置。

本作品聚焦这一衔接问题：从真实科研 PDF 建立页、块、表格和来源索引，先完成 `output_contract` 要求的答案与译文，并始终从任务范围生成关键原子断言。每条断言绑定最小充分原文及可解析位置，明确直接证据、间接推论、多源支撑、冲突和未支撑状态。该流程面向科研阅读中的实际复核成本，而不是用预写答案替代当前材料。

## 好作品

### 输入与处理流程

输入为 `case.json`、`task.md` 和实际 PDF；原始 `output_contract` 优先于通用字段示例。处理分为五步：

1. `pdf_evidence.py` 提取页面、阅读顺序块、bbox、表格矩阵、OCR 来源和文件哈希，并尽早保存诚实的结果封套。
2. `prepare` 生成通用候选及覆盖阅读顺序块的直接任务证据；模型用实际 task 引文声明页码和必填候选。本挑战的 `nanopublication_required` 固定为 `true`，问答和翻译不豁免关键断言。
3. `task-complete` 先保存答案、指定翻译和异形字段。引文回映射到当前源块；嵌套路径、翻译单元、负向检索范围和未决项均进入持久化记录。
4. 所有案例均处理 Nanopublication 语义批次；模型只负责当前批次的语义拆解、受控关系映射和证据选择。响应必须携带当前 `run_id`，不能复用其他案例或重复的结果。
5. `merge` 与 `verify` 确定性完成来源/条件敏感 ID、去重、跨论文与单元格检查、质量审计、任务证据复核及 TriG 导出。不合格断言保留在 JSON 并列入暂缓导出清单，不通过删除记录掩盖失败。

最小调用形式如下；完整任务范围与直接字段模板见 `SKILL.md`：

```bash
python environment/scripts/pdf_evidence.py \
  --case /input/case.json --task /input/task.md --input-root /input \
  --output /app/output --work /app/work --budget-seconds 120
python environment/scripts/nanopub_pipeline.py prepare \
  --case /input/case.json --task /input/task.md --extracted-dir /app/output \
  --output /app/output --work /app/work
# 按 SKILL.md 写 task_scope.json 后制定计划，再写 task_completion.json。
python environment/scripts/nanopub_pipeline.py plan \
  --case /input/case.json --task /input/task.md --output /app/output --work /app/work \
  --max-batches 32 --budget-seconds 360
python environment/scripts/nanopub_pipeline.py task-complete \
  --case /input/case.json --task /input/task.md --output /app/output --work /app/work
# 所有案例生成当前运行的 responses/，随后 merge、再次 task-complete、verify。
```

### 输出与复用资源

主要输出包括：

- `result.json`：全部原合同字段、`case_id`、状态、来源、不确定性、变更记录和运行指标；
- `task_completion.json`：直接字段绑定、翻译单元、负向检索范围与未决项；
- `nanopubs.json`、`nanopubs.trig`：原子断言、证据链及确定性四图序列化；
- `evidence_map.json`、`sources.json`、`quality_report.json`、`verification.json`、`manual_review.md`：复核与人工接管材料。

仓库提供字段字典、受控关系词表、粒度/证据规则、20 条公开论文开发样例、基准记录和 22 项合成回归。核心合并与 TriG 导出只使用 Python 标准库；PDF 层使用可用的 PyMuPDF 或 Poppler，扫描页需要 OCR 或人工接管。

适用于科研 PDF 的断言拆解、证据绑定、问答和指定/全文翻译。本挑战中的纯回答或翻译任务也生成任务范围内的关键断言；与科研 PDF 证据任务无关的一般翻译和自由润色不属于触发范围。图中未读取数值、未知元数据和不可读扫描页不得猜填。当前 TriG 未进行 trusty URI 签名或网络注册，机械质量标记也不等于语义准确率。

## 好效果

### 公开论文开发对照

既有对照使用三篇公开论文、每篇九段共享候选，不包含平台固定案例。首轮机械结果如下，详细口径见 `environment/docs/benchmark.md`：

| 指标 | Baseline | Skill |
|---|---:|---:|
| 断言数 | 53 | 117 |
| 原子率 | 79.25% | 100% |
| 实体/数字证据覆盖率 | 81.13% | 100% |
| 最小引文率 | 86.79% | **78.63%** |
| 锚点可解析率 | 100% | 100% |
| 字段结构完备率 | 0% | 100% |
| 受控关系率 | 0% | 100% |
| 输出合同完整通过论文数 | 0/3 | 3/3 |

最小引文率下降是保留的不利结果：补足指代和跨块证据会增加引文长度，不能通过删除必要上下文优化指标。第二遍独立重复产生 Baseline/Skill 77/96 条断言；两个按固定公开种子抽取的 20 条 Agent 语义审查样本分别为 19/20 与 20/20 三项全通过。该审查不是人类双盲标注或总体准确率估计。

首轮 Skill 生成使用 41 请求、536.195 秒，Baseline 为 17 请求、312.426 秒，因此未证明更快或更省请求。各条件只有两个独立重复，不能据此作显著性或稳定性区间声明。

### 版本对照与本版边界

历史有效结果为 71、67、64 和 70.3333 分。71 与 67 使用同一 Skill 字节但 trace 不同，说明单次结果不能分离流程与重复波动；64 版允许纯问答/翻译跳过断言且入口未安装引用脚本；70.3333 版验证了自包含清单和轻量导出器可以正常运行，但没有恢复完整 PDF/直接合同管线。随后 49 文件完整包的 Attempt 154045 仍在 standalone verifier 报 `RuntimeError`，`final_score=null`、`scoreIsFinal=false`，不是有效低分；官方公开记录没有异常栈。

本版采用差异化收缩修复：保留已试用的完整 PDF/合同/断言脚本与强制关键断言语义，删除正式运行不需要的 22 个历史 benchmark 文件，形成 27 文件包；manifest 改为 70.3333 分成功包使用的块式 YAML，删除测试报告中的本机绝对临时路径。上述变化消除了失败包与成功包之间的具体兼容性和私有路径差异，但在取得详细 verifier 异常前不声称已证明根因。本版固定案例效果仍待实际平台运行。

### 当前版本的回归证据

2026-12-10 最终合成回归 22/22 通过。新增正常链路验证了 PDF→直接答案→一条合成断言→TriG→verify 的完整过程；最终 `task-complete`、`verify` 和合同结构 CLI 均返回 0。篡改证据页码、跨运行响应、错误单元格、未完成翻译和无检索范围的“未报告”均按预期被拦截；字段级无法判断、缺推论链的间接断言、被改写的断言 ID 及最终无法判断状态也不会被报告为完整成功。

开发中还修复了正文被误列为作者后候选归零、计划路径漏传运行标识、空必填页范围误拒绝等问题。迁移到 `environment/` 后，同一 22 项回归再次全部通过；v3 的 6 个脚本与这次已测试版本逐文件 SHA-256 一致，测试报告已去除本机绝对路径。

独立上下文试用记录见 `environment/benchmark/fresh_context_trial.md`：在只要求回答、翻译和断言字段的合成合同中，代理使用 v3 实际打包脚本完成 PDF→直接字段→一条当前运行断言→四图 TriG→最终验证；最终 `verification.valid=true`，独立合同 CLI 通过，直接答案与译文均有真实块证据。首次无年份 PDF 按设计保留 `partial`，随后用明确标注年份的新合成 PDF 从头重跑，未猜测元数据或删除质量门控。

上述结果只说明合成夹具上的机械行为和打包资源可用性，不是正式案例语义表现、宿主自动发现或平台提分证据。固定三案例、三重复及与基础 Agent 的最终效果以平台实际运行和评分记录为准。
