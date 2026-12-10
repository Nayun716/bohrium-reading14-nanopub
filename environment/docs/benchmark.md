# 公开开发对照摘要

## 范围与来源

开发材料为三篇公开论文，每篇选择九段共享候选；不含平台固定案例或答案：

- P1：Deep Residual Learning for Image Recognition，arXiv:1512.03385，PDF SHA-256 `1e0651b6810ecba34a3dbc5b5b0209226f889004607c1f203540a48d64e5a93a`。
- P2：Highly accurate protein structure prediction with AlphaFold，PDF SHA-256 `6eae057a9faf4f671c3101e0745ed704460c6d3dec77243dfd3a9f2d2ab68970`。 [Nature](https://www.nature.com/articles/s41586-021-03819-2)
- P3：BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding，arXiv:1810.04805，PDF SHA-256 `5692a5514787a8c6727b4ff3b726a3385798bc68e12138d1d4af83947e2acf6e`。

Baseline 与 Skill 对同一候选分别生成断言。机械指标由随包 `scripts/evaluate_benchmark.py` 的相同实现计算；完整历史逐篇记录保留在公开仓库历史，不是本运行包的依赖。

## 首轮结果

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

最小引文率下降是保留的不利结果：补足指代和跨块证据会增加引文长度，不能删除必要上下文来优化该指标。

首轮 Skill 生成使用 41 请求、536.195 秒，Baseline 为 17 请求、312.426 秒；未证明更快或更省请求。第二遍独立重复产生 Baseline/Skill 77/96 条断言、24/58 请求、238.199/424.045 秒。两个按固定公开种子抽取的 20 条 Agent 语义审查样本分别为 19/20 与 20/20 三项全通过；这不是人类双盲标注、总体准确率估计或正式平台三重复结果。

## 使用边界

机械原子率、证据覆盖率和字段完备率只表示符合已编码规则。当前开发条件仅两个独立重复，不作显著性或稳定性区间声明。正式案例效果只能依据平台实际运行；本文件不能替代当前 PDF 的语义复核。
