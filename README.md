# Alpha Research Agent

面向量化因子研究的实验框架。当前主线是 **C：单 Agent 因子研究**；A/B 是已有基线实验，D 是后续多 Agent 对照实验。

## 研究原则

- **Agent 负责研究判断**：提出可证伪的经济假设、设计因子、解释实验结果。
- **Python 负责事实与计算**：公式校验、因子计算、Forward Return、Rank IC、ICIR、HAC 统计、生命周期筛选和 LightGBM 评估。
- **不让模型编造结果**：所有数值指标必须来自 Python 评估。
- **保留研究来源**：新因子记录父因子 ID；原始 G0 种子池不可覆盖。

## 实验路线

| 实验 | 内容 | 状态 |
|---|---|---|
| A | 50 个经典因子基线 | 已完成 |
| B | 遗传算法因子搜索 | 已有实验结果 |
| C | 单 Agent 假设驱动的因子种群研究 | 当前主线 |
| D | 多 Agent 研究对照 | 后续阶段 |

A/B 的历史代码、配置和结果作为基线保留。后续 C/D 使用统一研究时间边界；不要把 A/B 历史结果描述成已经按新口径重跑。

## 当前 C 实验

C 只使用一个 `single-researcher` Agent 身份。它在不同阶段完成假设提出、因子构造、自我审查/修改和结果解释；这些阶段不是多个独立 Agent。

初始种群为 `experiment_inputs/A_seed_pool.json` 中的 50 个 G0 因子。每轮可以保留原因子、修改/组合父因子或提出新因子。新候选通过 `parent_factor_ids` 保留 lineage。每轮候选先导出，再经过共同验证和生命周期筛选；不会自动覆盖 G0 或自动晋级。

### 环境准备

- Windows
- Python 3.11
- OpenCode 已安装并完成认证
- 本地数据目录包含 `panel.parquet`、`securities.parquet`、`membership_intervals.parquet`、`spy_benchmark.parquet`

安装项目：

```powershell
py -3.11 -m pip install -e .
opencode auth list
opencode models
python scripts/check_experiment_environment.py --data-dir .\\data --seed-pool .\\experiment_inputs\\A_seed_pool.json
```

预检只检查环境、数据文件元数据、种子池和 OpenCode 可用性，不会启动研究或计算整套因子。

### 启动一轮 C 研究

```powershell
python scripts/run_single_agent_round.py `
  --data-dir .\\data `
  --seed-pool .\\experiment_inputs\\A_seed_pool.json `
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

将 `provider/model` 替换成 `opencode models` 中可用的模型 ID。模型调用会产生 API 使用量和费用。

导出本轮通过 Reviewer 且完成 Python 评估的候选：

```powershell
python scripts/export_round_candidates.py `
  --ledger experiments\\C\\C-research-001\\ledger.jsonl `
  --output experiment_inputs\\C_round_001_candidates.json
```

候选导出不代表晋级。完成 2017–2019 共同验证和生命周期筛选后，才决定下一轮种群。

## D 实验

D 保留独立的多 Agent 实现，作为 C 的后续对照，不参与当前 C 实验。研究员配置位于 `configs/multi_agent.example.yaml`，角色提示位于 `.opencode/agents/`。只有进入 D 阶段时才运行 `scripts/run_multi_agent_round.py`。

## 统一研究边界（供 C/D 使用）

- **研究期：** 2000–2015；Agent 可见数据截至 2015-12-31，信号日期截至 2015-11-30。
- **共同验证期：** 2017–2019；信号日期截至 2019-11-29。
- **LightGBM：** 调参训练 2000–2015、验证 2016–2019；最终训练 2000–2019。
- **探索性 OOS：** 2020–2026-08-31。该区间此前已被查看，不是盲测。
- **标签：** 20 个交易日 Forward Return，定义为 `close[t+21] / close[t+1] - 1`；切分 purge 为 21 个交易日。
- **中性化：** 不使用静态行业字段进行历史行业中性化。

## 目录说明

- `src/alpha_research/`：Agent 适配、研究循环、因子、评估、生命周期、Memory。
- `scripts/`：实验启动、环境预检、候选导出和统一评估入口。
- `configs/`：D 实验配置。
- `.opencode/agents/`：C 的单 Agent 提示和 D 使用的角色提示。
- `experiment_inputs/A_seed_pool.json`：不可覆盖的 50 个 G0 初始因子。

本地数据、Memory、生命周期记录和实验产物均不提交到 Git。A/B 历史分支保留；不重写 Git 历史。
