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
```

数据文件、因子池、模型输出、Memory 和实验产物保存在本地，不提交到 Git。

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

## 单 Agent 研究

```powershell
python scripts/run_single_agent_round.py `
  --data-dir .\data `
  --seed-pool .\experiment_inputs\A_seed_pool.json `
  --question "Does temporary selling pressure predict short-term reversal?" `
  --scope "reversal conditioned on abnormal selling" `
  --model provider/model `
  --round-id C-research-001
```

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

- 2000–2015：因子研究，信号日期截至 2015-11-30。
- 2017–2019：共同因子验证与冻结。
- 2000–2012 / 2013–2016：LightGBM 迭代次数训练与验证。
- 2000–2019：最终 LightGBM 训练。
- 2020–2026-08-31：探索性样本外评估。

20 个交易日标签为 `close(t+21) / close(t+1) - 1`，数据切分采用 21 个交易日 purge。2020–2026 的结果此前已被查看，只能作为探索性 OOS 结果，不是盲测。

## 目录

- `src/alpha_research/`：核心 Agent、研究流程、因子、评估、Memory 与存储代码。
- `scripts/`：正式实验入口。
- `configs/`：正式实验配置。
- `.opencode/agents/`：Researcher、Factor Builder、Reviewer、Result Analyst 角色配置。
