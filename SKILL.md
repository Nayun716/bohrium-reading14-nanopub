---
name: evidence-bound-nanopublication-v2
description: Split claims in real scientific papers into independently falsifiable atomic assertions, bind each to minimum sufficient verbatim evidence with resolvable page/block/table anchors, audit qualifiers and relation direction, and export machine-readable JSON plus standards-structured Nanopublication TriG. Also use for scientific-PDF question answering or requested full/selected-text translation when the output contract requires evidence-bound answers or translations, even if no claim extraction is requested. Do not use for general prose editing, unconstrained summarization, translation unrelated to a source-PDF evidence task, or answers when no source evidence is available.
---

# Evidence-bound scientific reading and Nanopublication workflow

完成 `/input/case.json` 与 `task.md` 指定的科研阅读任务；每个案例都要从任务指定范围形成关键科学断言，同时完成直接答案、指定翻译和原合同字段。原始 PDF、`output_contract` 和明确任务范围优先于本文件中的通用示例。

所有脚本、词表、规则、示例和开发记录随包位于 `environment/`，入口清单为 `environment/resources.yaml`。运行时不需要克隆 GitHub，也不使用本机私人路径。

## 不可违反的约束

- 读取真实材料；文件名和领域标签不是内容证据。保留 `case_id` 与全部原始合同字段。
- 首先写出诚实的 `/app/output/result.json`，逐阶段改进。`success`、`partial`、`cannot_determine`、`refused` 不得混用。
- 直接问题、指定翻译和其他异形字段必须先完成，不能用全论文通用三元组替代本例答案。
- 一条断言只表达一个可独立判断真假的 subject–predicate–object 关系。并列实验结果与因果链拆开，保留条件、样本范围、模态、否定、时间和数值方向。
- `quote` 必须是证据候选原文的子串；`page`、`block_id`、`bbox`、`table_id`/单元格来自实际索引，不能由模型臆造。
- `direct` 表示证据直接陈述断言；`indirect` 必须有推论链；`multi_source` 表示多个来源片段共同支撑；`conflicting` 保留冲突双方。找不到依据时使用 `unsupported`，不补造证据。
- 来源元数据必须来自原文、文件元数据或明确检索记录。未取得的 DOI、ORCID、页码、年份和版本写 `null`，并增加 `uncertainty`。
- 模型负责任务范围判定、合同答案/翻译、断言语义拆解、最小证据选择与歧义关系映射。段块切分、锚点、ID、数字/引用/限定词检查、去重、质量检查与 TriG 导出均由脚本执行。
- 不读取其他案例、先前重复或其他条件的输出作为当前答案；所有响应和任务完成文件必须属于当前 `run_id` 与来源指纹。

## 1. 建立路径并识别任务边界

设 `SKILL_DIR` 为包含本文件的目录（竞赛安装路径为 `/skills/weekly-skill`），常规路径为：

```text
CASE=/input/case.json
TASK_MD=/input/task.md
INPUT_ROOT=/input
OUTPUT=/app/output
WORK=/app/work
```

读取案例、任务和原始合同，确定指定段落、页码、语种、问题、需要翻译/回答的附加字段以及环境资源。读取 `environment/docs/field-dictionary.md` 获取输出字段语义。纯论文翻译或问答仍属于本工作流，也必须形成任务范围内的关键断言；不能省略证据、断言或合同字段。

## 2. 确定性提取原论文证据

```bash
python "$SKILL_DIR/environment/scripts/pdf_evidence.py" \
  --case "$CASE" --task "$TASK_MD" --input-root "$INPUT_ROOT" \
  --output "$OUTPUT" --work "$WORK" --budget-seconds 120
```

脚本先保存最小结果，再写入 `document_<name>.json`、对应 `_evidence.jsonl`、可读 Markdown、真实 PNG 预览和运行清单。`task.md` 中明确数字页码可限制抽取范围；覆盖规则和 OCR 交接见 `environment/references/evidence-schema.md`。对扫描页优先使用平台 OCR；没有 OCR 时保留渲染图和人工接管位置，不转写不可读内容。仅需已有证据索引时可直接进入下一步，但索引必须来自当前输入。

检查涉及答案的页面预览、双栏顺序、表格矩阵、跨页续段、OCR 置信度和文本冲突。表格采用 `matrix/cells/spans`，图片中的曲线数值不能仅由像素臆测。正文不能因被误判为作者块而从候选中消失；发现此问题应复核几何分类，而不是接受空候选。

## 3. 准备证据并声明实际任务范围

```bash
python "$SKILL_DIR/environment/scripts/nanopub_pipeline.py" prepare \
  --case "$CASE" --task "$TASK_MD" --extracted-dir "$OUTPUT" \
  --output "$OUTPUT" --work "$WORK"
```

`prepare` 保存当前 `run_id`、`source_fingerprint`、通用候选和 `WORK/nanopub/task_evidence.json`。后者保留实际阅读顺序块，供问答和翻译使用；候选块不是已接受的科学结论。

阅读真实任务后写 `WORK/task_scope.json`：

```json
{
  "run_id": "<copy current run_id>",
  "task_quote": "<exact contiguous quote from task.md>",
  "required_pages": [],
  "required_candidate_ids": [],
  "nanopublication_required": true
}
```

没有额外页码或候选限制时使用空数组。`task_quote` 必须能回映射到实际任务文本；必填锚点不存在时脚本会拒绝计划。本挑战中 `nanopublication_required` 始终设为 `true`：即使直接任务只要求回答或翻译，也要从指定范围形成关键断言；不得用 `false` 跳过 Nanopublication。材料确无可支撑断言时保留空断言、实际检索范围和未决状态，不能编造。

## 4. 制定预算并先完成原合同字段

```bash
python "$SKILL_DIR/environment/scripts/nanopub_pipeline.py" plan \
  --case "$CASE" --task "$TASK_MD" --output "$OUTPUT" --work "$WORK" \
  --batch-size 8 --max-batch-chars 6000 --max-batches 32 \
  --budget-seconds 360 --elapsed-seconds <进入计划前已用秒数>
```

360 秒是通用断言阶段自身的启发式投影上限；`elapsed_seconds` 只记录此前耗时，不重复扣减。每批 1–8 段、源文不超过 6000 字符、估算输出不超过 12000 tokens。模型请求分配为：任务范围与直接字段 12、断言批次 32、证据复核 6、来源补全 4、重试与收尾 10，总计不超过 64。检查 `WORK/nanopub/plan.json` 和 `OUTPUT/budget_plan.json`；排除段、缺失必填页与覆盖不足必须保留 `partial`，不能静默删段以获得成功。

在任何通用断言语义处理之前，根据 `task_evidence.json` 完成本例答案、翻译和异形字段。写 `WORK/task_completion.json`：

```json
{
  "run_id": "<current run_id>",
  "source_fingerprint": "<current fingerprint>",
  "result_patch": {
    "answer": "<actual evidence-bound answer>",
    "translation": "<requested translation, when applicable>"
  },
  "evidence": [
    {
      "binding_id": "answer_1",
      "field_paths": [["answer"]],
      "candidate_id": "<actual source block candidate_id>",
      "quote": "<exact source substring>"
    },
    {
      "binding_id": "translation_1",
      "field_paths": [["translation"]],
      "candidate_id": "<actual source block candidate_id>",
      "quote": "<exact source substring>"
    }
  ],
  "translation_units": [
    {
      "binding_id": "translation_1",
      "field_path": ["translation"],
      "translated_text": "<text present in result_patch.translation>",
      "status": "translated"
    }
  ],
  "negative_results": [],
  "unresolved": []
}
```

只补丁原始合同字段，不改 `case_id`、状态、输入、文档、运行元数据或管线拥有的通用断言字段。示例同时展示回答与翻译；实际没有其中某一字段时，删除对应补丁值、绑定和翻译单元，不添加合同外字段。嵌套字段使用数组路径，例如 `["payload","answer"]`，每个非空直接值必须有覆盖该路径的证据绑定。长翻译按实际源块拆成多个 `translation_units`，合并所有译文到目标字段；每个 `translated_text` 必须出现在该字段中。未完成单元保留 `[UNTRANSLATED]`、原因和 `status=untranslated`，最终状态不得为 `success`。

确未报告时，`negative_results` 需要 `field_path`、`status=not_reported`、理由及实际 `searched_scope.candidate_ids/pages`；空检索范围不算证据。`not_applicable` 与 `cannot_determine` 也要给出具体理由；字段级 `cannot_determine` 和显式 `unresolved` 均保持 `partial`，不得作为已完成答案。

嵌套证据对象可用 `{"$evidence_ref":"answer_1","fields":["quote","page","block_id","artifact"]}` 展开。`$nanopubs_ref` 和 `$assertion_ref` 只引用本次合并后的真实对象，不使用预制 ID。

执行：

```bash
python "$SKILL_DIR/environment/scripts/nanopub_pipeline.py" task-complete \
  --case "$CASE" --task "$TASK_MD" --output "$OUTPUT" --work "$WORK"
```

此命令保存任务完成记录，但不是最终验证。若直接字段尚未完成，优先修正它们，再投入后续通用断言工作。

## 5. 处理所有案例的 Nanopublication 语义批次

本挑战不使用 `nanopublication_required=false`。逐批生成任务范围内的关键断言；只有当前材料经实际检索确无可支撑断言时才保留空 `responses/` 或空断言，并在最终状态中说明未决原因。不得因直接任务是问答或翻译而跳过本阶段。

对所有案例，逐文件读取 `WORK/nanopub/batches/batch_*.json`，严格按其中 `instructions` 和 `controlled_vocabulary` 生成新结果，保存为 `WORK/nanopub/responses/batch_NNN.json`。每个响应复制批次中的当前 `run_id`，覆盖该批全部 `seg_id`：

```json
{
  "run_id": "<copy current run_id from batch>",
  "batch_id": "batch_001",
  "results": [
    {
      "seg_id": "actual-input-id",
      "assertions": [
        {
          "statement": "self-contained single claim",
          "subject": {"text": "...", "type": null, "identifier": null},
          "predicate": "controlled relation",
          "object": {"text": "...", "type": null, "identifier": null},
          "qualifiers": {"conditions": [], "scope": null, "modality": null, "polarity": "positive", "temporality": null},
          "evidence_type": "direct",
          "evidence": [{"candidate_id": "actual-candidate-id", "quote": "exact minimal source substring", "inference_chain": null}]
        }
      ]
    }
  ]
}
```

要求：

1. 解析 `this/it/上述/该方法` 等指代后才写入断言；无法解析就保留疑点，不强行生成。
2. 一条原文有多个独立数值、比较维度或因果命题时分别建断言，不把整段粘贴到 `statement`。
3. `subject/predicate/object` 的方向与原文一致；`outperforms` 必须保留指标和比较对象，`causes` 不得由相关性扩写，`no_effect_on` 不得把“不显著”扩写为“完全无作用”。
4. 引文选择充分且尽量短；为条件、限定、样本和数值保留同一或额外证据锚点。引文跨块/页/表时使用 `multi_source` 和多个实际锚点。表格单元格使用零基 `cell{row,col}`，越界或内容不符会阻断 TriG。
5. 非英文断言保留原文专业术语，`quote` 始终保持原文。不要翻译证据引文来匹配断言。
6. 没有可支持断言的批次返回空 `assertions`；不要用其他批、示例或论文记忆补齐。
7. 模型响应失败时保留缺失批，仅重试该批。旧运行响应、重复 `seg_id`、跨论文证据和超范围响应会被拒绝。

## 6. 审核来源元数据

审阅 `OUTPUT/sources.json`。`authors` 初始值可为几何与人名形态候选，需与实际首页核对。任务允许时可用原文或明确来源检索补全标题、作者、年份、版本与标识符，但最多使用上述 4 次来源补全请求。把审查后的完整结构存为 `WORK/nanopub/source_review.json`，其对象含当前 `run_id`、`source_fingerprint` 和 `sources` 数组，并在 `merge` 时通过 `--source-review` 指定。

不得以常见论文记忆补填 DOI/ORCID；无证据字段保留 `null`/`[]` 及不确定性。`paper_id`、源 PDF 路径和 SHA-256 由脚本重新固定，来源复核不能改写这些抽取事实。未经来源复核可省略 `--source-review`，但必须保留不完整标记。

## 7. 合并、再次完成任务并验证双格式结果

```bash
python "$SKILL_DIR/environment/scripts/nanopub_pipeline.py" merge \
  --case "$CASE" --task "$TASK_MD" --output "$OUTPUT" --work "$WORK" \
  --source-review "$WORK/nanopub/source_review.json"

python "$SKILL_DIR/environment/scripts/nanopub_pipeline.py" task-complete \
  --case "$CASE" --task "$TASK_MD" --output "$OUTPUT" --work "$WORK"

python "$SKILL_DIR/environment/scripts/nanopub_pipeline.py" verify \
  --case "$CASE" --task "$TASK_MD" --output "$OUTPUT" --work "$WORK"

python "$SKILL_DIR/environment/scripts/validate_result.py" \
  --case "$CASE" --result "$OUTPUT/result.json" \
  --report "$OUTPUT/contract_validation.json"
```

第二次 `task-complete` 保留直接字段并解析必要的当前 Nanopublication 引用。`merge` 接受部分响应并输出诚实结果；`verify` 重算断言质量、运行隔离、直接字段绑定、译文单元、证据占位符和 TriG/JSON 一致性。遇到错误会返回非零，应检查文件并修复，不可删除断言或不确定性掩盖失败。`contract_validation.json` 只表示合同结构检查；最终完成状态以 `verification.json` 和 `result.status` 共同判断。

最终文件：

- `result.json`：原合同全部字段、运行状态、来源、不确定性和真实变更记录；
- `task_completion.json`：直接字段绑定、翻译单元、负向检索范围及未决项；
- `nanopubs.json`：逐断言包含规定字段、当前运行与来源指纹；
- `nanopubs.trig`：从 JSON 确定性生成的 Head、Assertion、Provenance、Publication Info 四个命名图；不合格候选留在 JSON 并列入 withheld IDs；
- `assertions.md`、`evidence_map.json`、`sources.json`：可读清单及来源链；
- `quality_report.json`、`verification.json`、`manual_review.md`：机械检查及人工接管项；
- `run_manifest.json`：PDF 抽取和合并阶段的真实工具与运行记录。

机械指标是复核线索，不是语义准确率。任何“高精度/显著提升”结论只可由实际对照和独立语义抽检支持，不能由 `confidence=high` 或合成测试通过率代替。

## 8. 异常处置与时间收尾

| 情况 | 处置 |
|---|---|
| 扫描版无文本层 | 使用 OCR JSON 交接；不可用时保留 PNG、标注页码与接管位置。 |
| 原文不可访问或加密 | 分别设置 `cannot_determine` 或 `refused`，写明权限/密码/下载原因。 |
| 跨图表证据 | 使用多个锚点；图注不能替代未读曲线数值。 |
| 找不到支撑 | 使用 `unsupported` 或有检索范围的 `not_reported`，进入人工清单。 |
| 证据冲突 | 双方定位进入 `conflicts`，不静默选边。 |
| 字段或元数据缺失 | `null`/空数组加具体 `field_notes` 或 `uncertainty`，不得填猜测值。 |
| 合同不明确 | 保留所有可发现字段，保持 `partial` 并说明歧义。 |
| 模型响应缺批或 JSON 错误 | 隔离并重试该批，保留缺失列表；不得复制其他批凑齐。 |

优先保证原合同字段和明确任务范围。720 秒时停止可选优化，最迟 780 秒形成首个完整可核验结果；剩余时间只修复明确错误并重跑验证，900 秒前结束。完整可复核的 `partial` 优于超时或删去不确定性的 `success`。

开发 self-test 与公开论文对照仅用于维护，不在正式案例运行。`environment/docs/benchmark.md` 记录开发期结果及不利项，不能替代当前案例的语义复核。
