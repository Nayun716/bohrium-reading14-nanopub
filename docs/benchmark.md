# 公开论文开发基准

## 边界与可复现材料

本页结果仅用于 Skill 开发对照，不是平台固定案例、正式评测、预留测试集或得分预测。`benchmark/` 下所有公开论文结果均带 `dev_` 或明确的开发标识；输入 PDF 不入包，`source.json` 记录公开 URL、访问日期和实际 SHA-256。`development_case.json` 仅定义三篇公开开发材料，`development_task.md` 描述从候选到结果的任务，不含标准答案。

P1 为 ResNet（arXiv 1512.03385，12 页），P2 为 AlphaFold（Nature s41586-021-03819-2，12 页），P3 为 BERT（arXiv 1810.04805，16 页）。两条件均接收同一九段候选和证据池，不接触对方提示或结果；每个条件使用同一父模型和文件工具，初始运行一次。`benchmark/dev_baseline_result_p*.json` 保存无 Skill 基线，`*dev_skill_result_p*.json` 为本 Skill 开发副本；后者仅移除运行时 `result.json` 中与 `assertions` 重复的 `nanopublications` 数组，以控制包体，不改变断言和证据。

每篇 Skill 计划选择九段，排除段保留于 `dev_run_manifest_p*.json`。实际基线为 53 条断言，Skill 为 117 条；三份 Skill 输出均为 `partial`，因为预算排除了其余候选，而不是“全文完备”或“全部通过人工审查”。

## 机械检查

以下比率使用 `evaluate_benchmark.py` 在当前最终输出上计算。原子率、充分性、最小性、锚点和限定词均含启发式判断；语义正确性由另列的独立 Agent 审查承担，不由这些百分比替代。

| 指标，三篇按断言数加权 | Baseline | Skill | Skill−Baseline |
|---|---:|---:|---:|
| 断言数 | 53 | 117 | +64 |
| 原子率 | 79.25% | 100% | +20.75 个百分点 |
| 实体/数字证据覆盖率 | 81.13% | 100% | +18.87 个百分点 |
| 最小引文率 | 86.79% | 78.63% | −8.16 个百分点 |
| 锚点可解析率 | 100% | 100% | 0 |
| 字段结构完备率 | 0% | 100% | +100 个百分点 |
| 受控关系率 | 0% | 100% | +100 个百分点 |
| 来源元数据键覆盖率 | 100% | 100% | 0 |
| 确定性内容 ID 一致率 | 0% | 100% | +100 个百分点 |
| 输出合同完整通过论文数 | 0/3 | 3/3 | +3 |

最小引文率下降是不可省略的不利结果。首轮多源证据资格审查发现 40 条过短引文并列指代问题，后补回指称前文或跨块证据；P2、P3 因此分别出现 −0.0784、−0.2571 的最终最小性差值。通过删除必要上下文提高最小性指标不可取。Baseline 的字段和关系低分还反映其未采用要求的候选数组与受控词表；两组元数据键覆盖率均高不代表现实年份、版本或责任人已知，缺失值仍保留 `null` 或不确定性。

`iteration_v1_metrics_p*.json` 保留证据扩展之前的对照，不用最终文件覆盖早期失败背景。`metrics_final_p*.json`、聚合 `metrics_final.json` 和两份实际输出共同构成本轮证据。命令形式：

```bash
python scripts/evaluate_benchmark.py \
  --case <public-dev-case.json> --batches <shared-batches/> \
  --baseline <baseline-result.json> --skill <skill-result.json> \
  --annotations <independent-agent-annotations.json> --output <metrics.json>
```

`--annotations` 可选；没有独立语义标注时，脚本明确返回 `semantic_accuracy: not measured`。Baseline 的数值 confidence 不转换为 Skill 的分类 confidence，也不作单调映射。

## 独立审查与修订

审查由独立 Agent 进行，不是人类标注，也不是双盲实验。按 P1/P2/P3 为 7/7/6 的定向配额选择 20 条，逐条判定 `faithful_to_source`、`evidence_supports`、`direction_correct`，证据必须支撑完整主客体、方向和限定词，不接受“论文别处可以支持”的补位推断。

初轮 20 条中 14 条通过，七处定向修订包括：P1 两条关系方向共担一条不合格记录；P1 的 56/20 层图证据从 `unsupported` 改为正文与图标签共同支撑的 `multi_source`；P2 两条促进关系交换促进因子和被促进对象；P3 自动编码器断言补绑直接证据；“this advantage”引文加入其先行成分。`dev_annotations_iteration_v2.json`、`dev_sample_assertions_iteration_v2.json` 与 `dev_revision_map.json` 保留初轮材料；修订后相同 statement 的新 ID 由复核 Agent 重新审查，不复制旧标签。

最终 `annotations.json` 为 20/20 三项同时通过；None/False 均为 0。该值是修订后的定向小样本观察，不是未经修订的准确率、随机样本估计、Baseline 对照语义提升或平台准确率。最终复核指出一条跨证据的推论链说明重复；该说明可编辑优化，但不改变两证据各自的原始引文或三项判定。

## 实测资源与比较限制

原生子会话事件按当前本题 `parent_session_id`、创建顺序和任务内容归属，模型请求计 `events` 中 `model/call-end`，时长为 `updated_at-created_at`。共同 PDF 准备不在两条件运行成本中。

| 开发阶段 | 模型请求 | 子会话时长 |
|---|---:|---:|
| Baseline 首轮三篇 | 17 | 312.433 s |
| Skill 首轮三篇 | 41 | 536.195 s |
| Skill 证据专项复核 | 26 | 270.941 s |
| Skill 定向修订 | 15 | 195.407 s |
| Skill 最终语义合计 | 82 | 1002.543 s |
| 初轮语义审查（评测开销） | 31 | 175.947 s |
| 最终语义审查（评测开销） | 22 | 150.052 s |

首轮 Skill 在 64 请求/900 秒的单次限制内，且比 Baseline 多 24 次请求、慢 223.762 秒；最终迭代合计则超过该限制。故不能宣称 Skill 更快、更省请求，亦不能把最终质量差异解释为严格同预算对照。每次条件仅一次，无方差或鲁棒性区间；没有 Baseline 的独立语义抽检。后续若需要公平的保留集疗效评估，应冻结脚本和模型版本，在新公开论文上为两条件设置相同实际预算，并独立标注两条件等配额随机样本。

开发过程经验证的限制包括：PDF 标题/作者进入候选、普通句首词被误报为专名、旧样例 ID 随证据哈希改变、来源元数据 `null`、自动去重可能误并不同编码证据、正文引文缺先行成分、以及源文件推断 relation 方向错误。这些记录均保留在代码测试、审查文件或本说明中，不以“全部通过”抹除。

## 复现注意

`budget_plan_final.json` 将实际九段范围与启发式 90 秒/段投影分开；该投影用于测试预算排除，不是观测时延。要执行公平比较，应由隔离 Agent 读取 `baseline-input` 或完整 Skill，而不是调用已保存的结果；本仓库只提供开发证据，不伪装成当前模型响应。公开 PDF 网络环境可能限流或 TLS 失败，无法下载时需如实标记，已有哈希的公开开发结果可以审阅但不可称为新运行。
