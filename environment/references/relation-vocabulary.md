# 关系类型受控词表

机器可读唯一真源为 `config/relation_vocab.json`；本文件解释用途与边界。自定义关系命名空间为 `https://w3id.org/nanopub-evidence-kit/relation/`。

## 标准词汇映射

| 内部值 | 映射 URI | 含义 |
|---|---|---|
| `is_a` | `rdf:type` | 实例/类别关系，TriG 中客体用资源 URI。 |
| `broader_than` | `skos:broader` | 上位概念。 |
| `narrower_than` | `skos:narrower` | 下位概念。 |
| `supports` | `cito:supports` | 提供支持，不等价于证明。 |
| `refutes` | `cito:refutes` | 提供反证。 |
| `cites` | `cito:cites` | 引用关系。 |

命名空间全称见 JSON 的 `standard_uris`。`rdf:`、`skos:`、`cito:` 分别使用 W3C RDF、SKOS 和 CITO 标准 URI。

## 科研断言关系

| 关系 | 使用条件 |
|---|---|
| `achieves` | 某方法/系统达到明确结果或指标；保留数值与评价条件。 |
| `outperforms` | A 在指定指标和条件下优于 B；主体方向不可逆。 |
| `improves` | A 改善某指标/性质；必须保留比较维度。 |
| `reduces`、`increases` | 变化方向及基线明确；数值保留在客体或条件中。脚本在证据出现反向变化词时加 `direction_suspect`，不自动改写方向。 |
| `causes` | 有因果设计或原文明确因果主张；保留因果强度，不从相关自动升级。 |
| `correlates_with` | 原文报告相关，保留相关范围/系数。 |
| `is_associated_with` | 关联但不特指统计相关。 |
| `no_effect_on` | 仅用于原文指定统计/实验范围内无显著作用，不能泛化为绝对无效。 |
| `requires`、`depends_on` | 必要条件和依赖方向明确。 |
| `measured_as` | 实体/指标测量为特定值或类别。 |
| `proposes` | 论文提出模型、方法或框架，不表述其效果。 |
| `evaluates` | 研究在某数据/指标上评估对象。 |
| `reports` | 论文报告观察/结果；只用于无法更具体映射且原句确为观察时。 |
| `compares_with` | 描述比较设计，优越方向用 `outperforms`。 |
| `predicts` | 模型/变量预测对象。 |
| `contains` | 组成关系。 |
| `enables` | 使某功能成为可能，不扩写为因果疗效。 |
| `has_property` | 无法归入更具体物理/计算属性的特征。 |
| `uses` | 方法/系统使用数据、工具或组件。 |

机器文件还给出中文标签、英文/中文关系 cue 和必要的限定要求。词表不含 `other`：无法映射时必须复核或标 `relation_not_controlled`，不能用过宽关系掩盖未知类型。新增关系需同时记录命名空间、定义、方向、证据要求与回归样例，再提升 `schema_version` 或资源版本。

## 映射与方向复核

先确定证据中谁作用于谁，再选择关系。对两组实验或对称指标，不能仅按名称排序生成三元组。`outperforms(A,B)`、`requires(A,B)` 与 `depends_on(A,B)` 的对象含义不同。脚本只在明确的反向词线索下加 `direction_suspect`，最终方向仍需原文语义复核。
