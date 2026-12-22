# Alpha Research Agent

面向量化因子研究的单 Agent / 多 Agent 自动化研究系统。

核心流程：`研究问题 → 假设 → 因子公式 → Python 校验与计算 → Reviewer → 结果归因 → Memory`。

LLM 负责研究假设、公式候选和研究解释；Python 负责公式安全校验、因子计算、Forward Return、Rank IC、ICIR、HAC 统计、生命周期管理和 LightGBM 评估。

## 正式功能

- 单 Agent 研究闭环，支持有限次数的 Reviewer 修改。
- 四个 Researcher 顺序执行的多 Agent 研究，使用独立研究方向和私有 Memory。
- 共享 Memory 在一轮研究开始前冻结。
- 因子生命周期管理：PROVISIONAL、ACTIVE、WATCH、QUARANTINE、RETIRED。
- 冻结因子池导出与合并。
- A/B/C/D 因子池统一验证及 LightGBM 对比。
- 研究日志、预算统计、结果摘要和数据哈希记录。

## 环境

- Windows、Python 3.11
- 已安装并完成认证的 OpenCode
- 本地市场数据目录，包含 `panel.parquet`、`securities.parquet`、`membership_intervals.parquet`、`spy_benchmark.parquet`

安装依赖：

```powershell
py -3.11 -m pip install -e .
opencode auth list
opencode models
python scripts/check_experiment_environment.py --data-dir .\data --seed-pool .\experiment_inputs\\A_seed_pool.json
```

预检脚本只检查 Python/依赖、四个 Parquet 文件是否存在且可读取元数据、种子因子池是否有效，以及 OpenCode 是否可调用；它不会启动 LLM 研究，也不会把数据加载进内存。数据文件、因子池、模型输出、Memory 和实验产物保存在本地，不提交到 Git。

## A 组初始因子池来源与兼容性

正式 A 组种子文件为 `experiment_inputs/A_seed_pool.json`，共保留 50 条 G0 初始因子，直接迁移自旧仓库 `Alpha-Mining-Harness/population.json`。旧池的构建口径是：从 158 条经典因子中，按 2000–2009 年样本期的绝对 20 日 Rank IC 排序，并以绝对相关性 0.8 为去重阈值，贪心选出 50 条。

迁移时保留原始公式、因子编号、家族、经济意义、预期方向和原始样本内成绩；文件中的“新引擎兼容性检查”记录了静态检查结果。当前新引擎白名单与 252 日窗口限制下，38 条通过静态兼容性检查；8 条涉及尚未支持的算子，另有 4 条涉及超限窗口。**这不代表 38 条已完成数据回测，也不代表其余 12 条已被删除或修复。** 直接评估这些因子前，应先处理对应兼容性问题。

## 四个 Researcher 正式研究

四人配置位于 `configs/multi_agent.example.yaml`：Behavioral Reversal、Information Momentum、Liquidity Dynamics、Volatility and Risk Premia。四人按顺序执行，各自使用独立研究 brief 和私有 Memory。

```powershell
python scripts/run_multi_agent_round.py `
  --data-dir .\data `
  --seed-pool .\experiment_inputs\A_seed_pool.json `
  --profiles configs/multi_agent.example.yaml `
  --question "Which market mechanisms explain short-horizon cross-sectional returns?" `
  --candidate-budget 12 `
  --evaluation-budget 12 `
  --max-hypotheses-per-researcher 1 `
  --candidates-per-hypothesis 1 `
  --llm-call-budget 40 `
  --load-end 2015-12-31 `
  --data-as-of 2015-12-31 `
  --start-date 2000-01-03 `
  --end-date 2015-11-30 `
  --artifact-root experiments/D `
  --memory-root memory/D `
  --lifecycle-root lifecycles/D `
  --round-id D-research-001 `
  --model provider/model
```

将 `provider/model` 替换成 `opencode models` 中可用的模型 ID。模型调用会产生 API 使用量和费用。

## C：单 Agent 因子种群研究

C 实验由一个统一的 `single-researcher` Agent 负责整个研究过程。它不是每个因子配一个 Agent，也不是四个不同角色各自独立决策。研究假设、因子构造、公式自审/修改和结果解释由同一个 Agent 身份在不同研究阶段完成；Python 只负责公式校验、数值计算、统计评估和生命周期记录。

初始种群是 A 实验的 50 个 G0 因子。Agent 读取整个种群目录，识别因子家族与研究空白，但不要求逐个改写 50 个因子。每轮可以：
- 保留原有因子；
- 基于一个或多个父因子提出有经济机制的新变体；
- 提出有明确机制的新因子；
- 根据实证结果建议后续研究方向。

所有新因子都通过 `parent_factor_ids` 保留来源。原始 50 个因子的 ID 和公式不会被覆盖或静默删除。每轮结果先导出为待审核候选池；经共同验证和生命周期规则处理后，再把合格种群作为下一轮输入。这样种群可以逐轮演化，同时保留完整 lineage，避免 Agent 因单轮噪声直接淘汰原始因子。

单轮启动示例：

```powershell
python scripts/run_single_agent_round.py `
  --data-dir .\data `
  --seed-pool .\experiment_inputs\A_seed_pool.json `
  --question "Does temporary selling pressure predict short-term reversal?" `
  --scope "reversal conditioned on abnormal selling" `
  --load-end 2015-12-31 `
  --data-as-of 2015-12-31 `
  --start-date 2000-01-03 `
  --end-date 2015-11-30 `
  --horizon 20 `
  --model provider/model `
  --artifact-root experiments/C `
  --memory-root memory/C `
  --lifecycle-root lifecycles/C `
  --round-id C-research-001
```

将 `provider/model` 替换成 `opencode models` 中可用的模型 ID。模型调用会产生 API 使用量和费用。该入口每次运行一轮；下一轮将上一轮经审核、验证后的种群文件通过 `--seed-pool` 输入，不会自动覆盖 G0 种子池。

单轮结束后，将已通过 Reviewer 且完成 Python 评估的候选导出为待审核种群文件：

```powershell
python scripts/export_round_candidates.py `
  --ledger experiments\C\C-research-001\ledger.jsonl `
  --output experiment_inputs\C_round_001_candidates.json
```

候选导出不等于自动晋级。需要先执行既定的 2017–2019 共同验证与生命周期筛选，再决定哪些候选进入下一轮种群。保留原始 G0 文件作为不可变基线。

## A/B/C/D 统一比较

四组输入因子池须先准备好，并经过共同的 2017–2019 生命周期验证，导出冻结池：

- A：初始种子因子池
- B：传统进化搜索基线
- C：单 Agent 研究结果
- D：四个 Researcher 的多 Agent 研究结果

```powershell
python scripts/run_abcd_experiment.py `
  --data-dir .\data `
  --pool-a experiment_inputs\A_frozen.json `
  --pool-b experiment_inputs\B_frozen.json `
  --pool-c experiment_inputs\C_frozen.json `
  --pool-d experiment_inputs\D_frozen.json `
  --experiment-id abcd-001 `
  --output-root results\abcd `
  --evaluation-mode both
```

该脚本输出实验清单、验证指标、匹配因子 ID、LightGBM 指标和对比摘要。缺少任一组输入时，不构成完整的四组比较。

## 其他正式入口

- `scripts/run_lightgbm_evaluation.py`：冻结因子池的 LightGBM 评估。
- `scripts/initialize_factor_lifecycle_pool.py`：初始化基线因子生命周期。
- `scripts/validate_factor_lifecycle.py`：更新生命周期并导出 ACTIVE 因子池。
- `scripts/export_frozen_factor_pool.py`：导出冻结因子池。
- `scripts/export_round_candidates.py`：导出研究轮候选因子。
- `scripts/merge_candidate_pools.py`：合并候选池。
- `scripts/update_factor_lifecycle.py`：更新因子生命周期。

## 研究时间边界

- 2000–2015：因子研究，信号日期截至 2015-11-30；Agent 数据可见截止日为 2015-12-31。
- 2017–2019：共同因子验证与冻结，信号日期截至 2019-11-29。
- 2000–2015 / 2016–2019：LightGBM 训练与验证，验证信号日期截至 2019-11-29。
- 2000–2019：最终 LightGBM 训练，信号日期截至 2019-11-29。
- 2020–2026-08-31：探索性样本外评估。

20 个交易日标签为 `close(t+21) / close(t+1) - 1`，数据切分采用 21 个交易日 purge。由于标签需要未来价格，配置中的 2019-11-29 是 2019 年末前可成熟的最后信号日期；`data_end` 可延伸至 2026-09-30 以支持标签和探索性测试。2020–2026 的结果此前已被查看，只能作为探索性 OOS 结果，不是盲测。

## 目录

- `src/alpha_research/`：核心 Agent、研究流程、因子、评估、Memory 与存储代码。
- `scripts/`：正式实验入口。
- `configs/`：正式实验配置。
- `.opencode/agents/`：Researcher、Factor Builder、Reviewer、Result Analyst 角色配置。
