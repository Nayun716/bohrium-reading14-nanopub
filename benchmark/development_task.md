# 公开论文开发任务

对 `development_case.json` 所列三篇公开论文每篇使用相同九段候选和固定证据池。无 Skill 条件与 Skill 条件相互隔离，使用同一父模型和文件工具，各运行一次初始生成。

任务是：按证据粒度生成原子科研断言，选择受控关系，绑定实际 quote/page/block/bbox，保留 source/version/uncertainty；由确定性脚本核验 ID、去重、引文、字段与限定词，输出部分覆盖的 JSON 与 Nanopublication TriG。被预算滤掉的段没有断言，不应当作零发现；状态保持 `partial`。

这是公开论文开发任务，不是平台固定案例，也不含正式答案。保存的 `dev_*result*.json` 是对照证据，不得交给模型当新论文答案。评估科学忠实性另行独立 Agent 审查，不能用机械规则代替。正负结果、模型调用与运行限制见 `../docs/benchmark.md`，源代码哈希与公开 URL 见 `source.json`。
