# PDF to Evidence Nanopublication Skill

从多页科研 PDF 和合同化 task 输入中提取可定位证据，先完成本例答案、指定翻译和异形字段，再按任务需要经预算化候选规划、模型语义拆解和确定性核验输出原子断言 JSON 与 Nanopublication TriG。

## 适用范围

用于用户明确提到 nanopublication、纳米知识发布，或要求从科研文献抽取可引用的原子断言、主谓宾关系、证据锚点、来源版本和限定词的任务。也用于原合同要求证据绑定答案或译文的科研 PDF 问答、指定段落翻译和全文翻译，即使不要求生成断言。支持数字/扫描混合 PDF、多列物理布局、表格、跨块证据与预算终止。

不用于与科研 PDF 证据任务无关的普通翻译、无科研证据的一般问答、纯润色，也不把预计算开发输出当成新输入答案。正式 case 输入不得读取本仓库的开发结果。详细触发边界见 `SKILL.md`。

## 核心保证

- 页、块、bbox、候选字符、ID、引文回映射、去重、质量检查与导出由脚本完成；当前 `run_id` 和来源指纹阻止跨案例、跨重复复用。
- 模型处理任务范围、直接答案/翻译、断言、关系与证据选择，不能生成锚点或修改机械校验结果。
- 断言 ID 版本为 `source-spo-qualifiers-evidence-anchors/v2`：哈希输入含规范化 SPO、结构化限定及限定/数值线索、来源论文/PDF 哈希/版本、排序证据引文和实际锚点；重述去重，不同来源、条件或证据模式不静默合并。
- direct/indirect/multi_source/conflicting/unsupported 五态有别。证据不足、方向存疑、冲突、锚点/单元格无效、限定词不足、ID 不一致或间接断言缺少推论链的候选保留 JSON，但由 `eligible_for_trig()` 阻断 TriG 并列入 withheld IDs。
- 缺论文、OCR、响应、时间或证据时诚实输出 `partial`/`cannot_determine`/`refused`，不编造论文元数据或科学事实。

## 文件导航

- `SKILL.md`：实际工作流、检查点、显式模型输出格式和异常处理。
- `scripts/pdf_evidence.py`：PDF/OCR/表格/跨列与 contract 处理，复用现有阅读任务提取实现。
- `scripts/nanopub_pipeline.py`：prepare/plan/task-complete/merge/verify/export，以及任务字段绑定、运行隔离、预算计划、质量规则和 RDF 序列化。
- `scripts/case_io.py`、`validate_result.py`：文档隔离、路径拒绝规则与输出合同保护。
- `scripts/evaluate_benchmark.py`：公开开发对照，不估计平台评分。
- `scripts/self_test.py`：22 项合成成功/失败与回归测试，含完整 PDF→答案→断言→TriG→verify 正常链路。
- `config/`、`references/`、`docs/`：规则、词表、字段字典、方法、适用限制和审查记录。
- `examples/`：输入格式、20 条公开论文开发样例和相应 TriG。
- `benchmark/`：公开输入哈希、开发基线/Skill 结果、指标、抽样注释和实测报告。

## 环境与调用

Python 3.12 已实测。PDF 层优先使用 PyMuPDF；无此依赖时使用 Poppler `pdftotext -bbox-layout`，扫描 PDF 优先使用平台图像工具或可安装的 Tesseract。核心合并、核验和 TriG 导出只用标准库，不依赖网络，不静默安装商业组件。

在 Skill 根目录运行：

```bash
# PDF 原始证据与最小合同结果；输出必须隔离
python scripts/pdf_evidence.py \
  --case <case.json> --task <task.md> --input-root <input/> \
  --output <extracted/> --work <work/> --budget-seconds 120

# 规范候选、直接任务证据、来源元数据与当前运行标识
python scripts/nanopub_pipeline.py prepare \
  --case <case.json> --task <task.md> --extracted-dir <extracted/> \
  --output <output/> --work <work/>

# 先按 SKILL.md 写 task_scope.json，再制定 360 秒通用断言阶段计划
python scripts/nanopub_pipeline.py plan \
  --case <case.json> --task <task.md> --output <output/> --work <work/> \
  --batch-size 8 --max-batch-chars 6000 --max-batches 32 --budget-seconds 360

# Agent 按 task_evidence.json 写 task_completion.json，先回答原合同问题/翻译
python scripts/nanopub_pipeline.py task-complete \
  --case <case.json> --task <task.md> --output <output/> --work <work/>

# 仅在任务需要时，Agent 阅读 batches/ 并生成当前 run_id 的 responses/。
# 不用关键字扫描代替模型，不读取开发样例充当答案。
python scripts/nanopub_pipeline.py merge \
  --case <case.json> --task <task.md> --output <output/> --work <work/> \
  --source-review <optional-source-review.json>
python scripts/nanopub_pipeline.py task-complete \
  --case <case.json> --task <task.md> --output <output/> --work <work/>
python scripts/nanopub_pipeline.py verify \
  --case <case.json> --task <task.md> --output <output/> --work <work/>
python scripts/validate_result.py \
  --case <case.json> --result <output/result.json> --report <output/contract_validation.json>
```

输出包括 `result.json`、`task_completion.json`、`nanopubs.json`、`nanopubs.trig`、`evidence_map.json`、`quality_report.json`、`run_manifest.json`、`verification.json` 与 `contract_validation.json`。`result.artifacts` 中声明的文件必须存在。`model_requests` 在缺乏真实使用日志时为 `null`，不能写成虚构的 0，也不能从批次数推断全 Agent 调用数。`contract_validation.json` 只检查合同结构，任务证据和 TriG 最终状态以 `verification.json` 为准。

普通 OCR-first、安静安装、超时、同名多 PDF、跨栏、合并单元格、公式编号、合同保留、任务答案/翻译绑定、负向检索范围、当前运行隔离、正文作者误过滤、来源/条件身份、表格单元格、引文回映射、空候选、TriG 阻断及完整成功验证都有测试。若系统临时目录被沙箱限制，先以 shell 建立工作目录，再运行：

```bash
python scripts/self_test.py \
  --temp-root <pre-created-fixtures-dir> --output benchmark/self_test_results.json
```

测试可能留下合成夹具，代码不会提升权限或递归强制删除目录。

## 说明性样例与基准

`examples/sample_assertions.json` 恰含本开发期公开论文的 20 条最终审查断言，`sample_assertions_trig.txt` 以 ARM 支持的 `.txt` 资源扩展名保存相应 20 组四图 TriG，格式及内容未改变；运行生成的 `.trig` 文件按工作目录单独输出，不作为 Skill 资源上传；页缺文本、定位失效问题时应在 PDF 原件中复核，不应把样例当作可迁移的新 question 答案。

开发对照的机械字段结构与受控关系约束明显改善。首轮 Skill 最小引文率低于 Baseline（86.79%→78.63%），原因是补足必要指代和跨块证据；该负向结果永久保留。独立第二遍 Baseline/Skill 分别产生 77/96 条断言，Skill 的机械指标为 100%，断言产出和最小率存在运行间差异，不回改首轮记录。

语义审查分为首轮定向修复后的 20 条复核，以及第二遍按公开种子随机抽取的两个 20 条随机审查样本；后者 Baseline/Skill 分别为 19/20 与 20/20。这些数字只描述公开开发样本，不是人类双盲标注、全量人工 QA、总体准确率或平台成绩。

82 请求/1002.543 秒为首轮三个公开案例的初始生成、证据专项复核和定向修订三个阶段合计；初始三案例整轮为 41 请求/536.195 秒。第二遍为 Baseline 24 请求/238.199 秒，Skill 58 请求/424.045 秒，审查开销另计。资源不完全相等，未证明同预算效果或效率优势。详见 `docs/benchmark.md`、`docs/manual_audit.md`、`docs/limitations.md` 和 `benchmark/metrics_repetition2.json`。

## 许可证与公开来源

本仓库 PDF 原文件不入库。三篇公开论文的来源 URL、SHA-256 与下载限制见 `benchmark/source.json`；源元数据未知时保持 `null`、版本不明或不确定性，不能从 arXiv 编号、网页 URL 或参考文献倒推。按照来源各自许可使用原文引文，并重读不确定的扫描/图形材料。
