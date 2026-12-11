# 最小调用示例（合成数据，不是正式案例或平台答案）

设有一页合成 PDF，题名 `Synthetic Nanopublication Study`，作者 `A. Example`，正文块 `p1_b004` 为：

> In the synthetic corpus, Method S reduced error from 8.0% to 5.0% under the frozen-baseline condition.

`case.json` 的原合同同时要求断言、直接回答和嵌套翻译：

```json
{
  "case_id": "synthetic-case",
  "output_contract": {
    "type": "object",
    "properties": {
      "assertions": {"type": "array"},
      "answer": {"type": "string"},
      "payload": {
        "type": "object",
        "properties": {"translation": {"type": "string"}},
        "required": ["translation"]
      }
    },
    "required": ["assertions", "answer", "payload"]
  }
}
```

先按 `SKILL.md` 保存含这三个字段的 `result.json`。`evidence_index.json` 使用同一 `case_id`，在 `documents[0]` 中记录实际论文来源，并把上述原文写入 `blocks[0]`：`block_id=p1_b004`、`page=1`，坐标和工具字段记录真实提取结果；合成示例可使用明确标注的 `synthetic-example`。

`nanopubs_draft.json` 的最小断言为：

```json
{
  "case_id": "synthetic-case",
  "assertions": [
    {
      "statement": "Method S reduced error from 8.0% to 5.0% under the frozen-baseline condition in the synthetic corpus.",
      "subject": {"text": "Method S", "type": null, "identifier": null},
      "predicate": "reduces",
      "object": {"text": "error from 8.0% to 5.0%", "type": null, "identifier": null},
      "qualifiers": {"conditions": ["frozen-baseline condition"], "scope": "synthetic corpus", "modality": null, "polarity": "positive", "temporality": null},
      "evidence_type": "direct",
      "evidence": [{"block_id": "p1_b004", "quote": "In the synthetic corpus, Method S reduced error from 8.0% to 5.0% under the frozen-baseline condition."}],
      "inference_chain": []
    }
  ]
}
```

运行：

```bash
python "$SKILL_DIR/environment/scripts/finalize_nanopubs.py" \
  --case "$CASE" --index "$WORK/evidence_index.json" \
  --draft "$WORK/nanopubs_draft.json" \
  --result "$OUTPUT/result.json" --output "$OUTPUT"
```

最终脚本重算 ID，从索引补入页码、bbox、提取工具和论文来源，并在保留 `answer` 与 `payload.translation` 的前提下更新 `assertions`。`example_output.json` 是同一合成任务的 `nanopubs.json` 示意；正式案例必须引用当前证据索引，不能复制其中的合成标识或内容。

维护者可运行：

```bash
python "$SKILL_DIR/environment/scripts/self_test.py"
```

这些测试只验证硬完整性、合同保持和序列化，不证明正式案例的科学内容准确。
