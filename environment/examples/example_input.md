# 最小调用示例（合成数据，不是正式案例或平台答案）

设有一页合成 PDF，含题名 `Synthetic Nanopublication Study`、作者 `A. Example`，以及摘要：

> In the synthetic corpus, Method S reduced error from 8.0% to 5.0% under the frozen-baseline condition.

`case.json`：

```json
{
  "case_id": "illustrative-synthetic-001",
  "pdf_path": "synthetic.pdf",
  "output_contract": {
    "type": "object",
    "properties": {"assertions": {"type": "array"}},
    "required": ["assertions"]
  }
}
```

按 `SKILL.md` 的顺序运行 PDF 提取、`prepare`、`plan`，模型仅处理生成的批次，然后运行 `merge/verify`。Windows 控制台若遇 Unicode 编码问题，可设置进程环境 `PYTHONIOENCODING=utf-8`，不要更改原文中的连字或符号。

示意响应必须引用实际生成批次中的 `seg_id` 和 `candidate_id`，不能照抄这里的占位文本用于真实运行。
