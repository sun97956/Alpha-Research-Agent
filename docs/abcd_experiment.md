# A/B/C/D 实验执行手册

本手册说明如何在本地运行四组因子池的统一评估。四组池必须先完成生成、验证和冻结；本项目不会伪造旧系统结果，也不会把候选池自动视为有效因子池。

## 1. 四组定义

| 组别 | 含义 | 输入因子池 |
|---|---|---|
| A | 初始种子因子基线 | V1 初始种子池快照 |
| B | 传统 Agent 因子进化搜索 | Alpha-Mining-Harness 第三窗口样本期进化后、窗口验证前的因子池 |
| C | 单 Agent 研究 | 单 Agent 候选经 2017–2019 生命周期验证后导出的 ACTIVE 因子池 |
| D | 多 Agent 研究 | 多 Agent 候选经 2017–2019 生命周期验证后导出的 ACTIVE 因子池 |

注意：B 是旧版 Alpha-Mining-Harness 的 Agent 进化搜索方法，不是完全不使用 LLM 的随机或规则搜索。B 需要按旧仓库原有流程单独运行；新仓库的统一实验脚本负责对四组已冻结因子池进行同口径下游比较。

## 2. 数据与时间边界

- A/B/C/D 四组的因子候选均在 2015-12-31 冻结：信号日期最多到 2015-11-30，研究上下文最多看到 2015-12-31。这样与 V1 第三窗口的 2006–2015 样本期对齐。
- 因子共同验证：2017–2019，按三个非重叠年度信号区间记录生命周期证据：2017-01-01 至 2017-11-29、2018-01-01 至 2018-11-29、2019-01-01 至 2019-11-29。提前结束每个年度区间是为了让该区间最后一个信号的 20 日 forward-return 标签在年末前成熟，避免持有期跨入下一验证块。2016 不用于因子生成或筛选，保留在 LightGBM 内部调参验证段中。
- LightGBM 调参：2000–2012 训练、2013–2016 验证，使用 21 个交易日 purge。
- LightGBM 最终训练：2000–2019 中标签已成熟的样本。
- 最终测试：2020-01-02 至 2026-08-31。该区间此前已被项目探索性查看，不是完全未见的盲测。

不能使用 2020–2026 的预测表现挑选公式、确定因子数、调模型参数或改变实验协议。2020–2026 只能作为当前冻结方案下的探索性 OOS 报告。

## 3. 本地环境

建议使用 Python 3.11 或 3.13。两个仓库并排放置：

~~~text
workspace/
  Alpha-Research-Agent/
  Alpha-Mining-Harness/
    population.json
    data/
      panel.parquet
      securities.parquet
      membership_intervals.parquet
      spy_benchmark.parquet
~~~

Windows PowerShell 从 Alpha-Research-Agent 目录执行：

~~~powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
pytest -q
ruff check .
~~~

先从 Alpha-Mining-Harness 的 GitHub Release（tag: data）下载 data.zip，并解压到 Alpha-Mining-Harness/data。不要把 Parquet、模型预测、Memory 或实验产物提交到 Git。

## 4. 准备 A 和 B

**A：初始种子池。** 在旧版传统搜索开始修改 population.json 之前，先复制一份不可变快照：

~~~powershell
New-Item -ItemType Directory -Force experiment_inputs
Copy-Item ..\Alpha-Mining-Harness\population.json .\experiment_inputs\A_seed_pool.json
~~~

复制后核对 A 文件：应有 50 条因子，编号从 \`G0-\` 开始，\`代数\` 全部为 0，状态全部为“在池”。如果你本地的 V1 population.json 已经被旧实验改过，不要把它当 A；从干净的 Alpha-Mining-Harness checkout 重新取得初始文件。

**B：传统搜索池（必须在验证前截取）。** 旧仓库第三窗口的搜索样本期是 2006–2015，原 V1 验证期是 2016–2019。\`validate.py --window 3\` 会在验证后写出 \`research/evolution/population_window3.json\`；该文件已经看过验证数据，**禁止作为本实验 B 输入**。

在旧仓库完成前两个窗口后，按以下顺序执行第三窗口：

~~~powershell
# 1. 从第二窗口验证后的状态恢复种群
Copy-Item .\research\evolution\population_window2.json .\population.json

# 2. 生成第三窗口材料包
python gen_context.py

# 3. 在 Alpha-Mining-Harness 仓库根目录启动 OpenCode
opencode
~~~

在 OpenCode 会话中，让主 Agent 阅读 \`SKILL.md\` 和 \`research/evolution/context_round3.md\`，按照 SKILL.md 为每条在池因子生成一条候选。候选应先原样存入 \`research/evolution/round3_incoming.json\`；通过杂交次数检查后，再按 \`loop.py\` 所需 JSON 格式写入 \`research/evolution/candidates_round3.json\`。每个候选至少包含 \`亲本\`、\`方法\`、\`公式\`、\`预期符号\` 和 \`机制假设\`。不要让 Agent 修改 \`population.json\` 或直接运行 \`validate.py\`。

然后回到 PowerShell 执行：

~~~powershell
# 4. 只在 2006-2015 搜索样本期内评价候选
python loop.py --candidates .\research\evolution\candidates_round3.json --train-start 2006-01-03 --train-end 2015-12-31

# 5. 关键：loop.py 刚结束、validate.py 尚未运行时，立即保存 B
Copy-Item .\population.json ..\Alpha-Research-Agent\experiment_inputs\B_prevalidation.json
~~~

第三窗口的 \`validate.py --window 3\` 不要在截取 B 之前运行。若需要完成 V1 自己的第三窗口验证，可在 B 快照保存后再运行，但该验证产物不作为本次共同验证的输入。把旧仓库 commit、OpenCode 模型 ID、round3 候选文件、ledger 和 B_prevalidation.json 的 SHA256 一起归档。
## 5. 运行 C：单 Agent

先检查 OpenCode 已安装、已认证，且模型 ID 可用：

~~~powershell
opencode --version
opencode auth list
opencode models
~~~

然后运行小预算单 Agent 研究轮次：

~~~powershell
python scripts/run_single_agent_round.py --data-dir ..\Alpha-Mining-Harness\data --seed-pool .\experiment_inputs\A_seed_pool.json --question "Which market mechanisms explain short-horizon cross-sectional returns?" --scope "reversal and temporary price pressure" --scope "liquidity shocks and trading frictions" --model provider/model --round-id C-research-001 --artifact-root experiments/C --memory-root memory/C --lifecycle-root lifecycles/C --load-end 2015-12-31 --data-as-of 2015-12-31 --start-date 2000-01-03 --end-date 2015-11-30 --max-hypotheses 2 --max-candidates 4 --max-evaluations 4 --llm-call-budget 20
~~~

将 provider/model 替换为 opencode models 输出中真实可用的模型 ID。默认候选公式、静态检查、Reviewer 和数值评价均会记入本轮 JSONL ledger。

导出本轮接受且已完成数值评估的候选：

~~~powershell
python scripts/export_round_candidates.py --ledger experiments/C/C-research-001/ledger.jsonl --output experiment_inputs/C_candidates.json
~~~

候选报告中的状态是“待人工冻结”，并不表示因子已通过 OOS 验证。单 Agent 运行还会在本轮 ledger 同目录自动写入 `summary.json`，其中包含 ledger 路径和 LLM 调用预算。

## 6. 运行 D：多 Agent

~~~powershell
python scripts/run_multi_agent_round.py --data-dir ..\Alpha-Mining-Harness\data --seed-pool .\experiment_inputs\A_seed_pool.json --profiles configs/multi_agent.smoke.yaml --question "Which market mechanisms explain short-horizon cross-sectional returns?" --model provider/model --round-id D-research-001 --artifact-root experiments/D --memory-root memory/D --lifecycle-root lifecycles/D --candidate-budget 4 --evaluation-budget 4 --max-hypotheses-per-researcher 1 --candidates-per-hypothesis 2 --llm-call-budget 20 --load-end 2015-12-31 --data-as-of 2015-12-31 --start-date 2000-01-03 --end-date 2015-11-30
~~~

当前 manager 按研究员顺序执行，不是并行执行。命令输出中的 researcher_results 包含每位研究员的 ledger_path；此外，`experiments/D/D-research-001_summary.json` 会自动保存完整轮次 summary。对每条 ledger 分别运行 export_round_candidates.py，输出为不同 JSON 文件，再合并：

~~~powershell
python scripts/export_round_candidates.py --ledger "第一位研究员的 ledger_path" --output experiment_inputs/D_researcher_1.json
python scripts/export_round_candidates.py --ledger "第二位研究员的 ledger_path" --output experiment_inputs/D_researcher_2.json
python scripts/merge_candidate_pools.py --input experiment_inputs/D_researcher_1.json --input experiment_inputs/D_researcher_2.json --output experiment_inputs/D_candidates.json
~~~

如果配置了三位或更多研究员，对每条账本导出一次，并为合并命令增加对应的 --input 参数。合并程序会保留跨研究员的精确重复公式，供后续冗余分析。

## 7. A/B/C/D：共同 2017–2019 生命周期验证并冻结因子池

候选池不可以直接传给 LightGBM。四组必须使用相同 LifecyclePolicy，并按共同 cohort freeze date 2015-12-31 建立生命周期记录。A/B 是基线因子，初始化记录只表示它们进入本实验共同验证队列的时间，不代表这些因子的原始发明日期。

先为 A、B 建立 PROVISIONAL 记录：

~~~powershell
python scripts/initialize_factor_lifecycle_pool.py --candidate-pool experiment_inputs/A_seed_pool.json --records-dir lifecycles/A
python scripts/initialize_factor_lifecycle_pool.py --candidate-pool experiment_inputs/B_prevalidation.json --records-dir lifecycles/B
~~~

C/D 的研究脚本在候选通过 Reviewer 且完成确定性评价后，已经在 `--lifecycle-root` 指定目录中写入独立的 PROVISIONAL 生命周期 JSON 记录。因此，**不要再对 C/D 运行初始化工具**，否则会因为记录已存在而拒绝覆盖。只需把候选导出报告传给验证脚本，并添加 `--include-nonactive`：这是因为候选报告中的状态为“待人工冻结”，不是 ACTIVE。验证脚本会用候选 ID 找到研究轮次已创建的生命周期记录。若报告显示某个候选缺少记录，说明该候选没有完成评价或运行产物不完整，应先检查 ledger 和 lifecycle 目录，不要手动伪造记录。

所有 C/D 研究命令都显式设置 `--load-end 2015-12-31 --data-as-of 2015-12-31 --end-date 2015-11-30`。接着四组统一执行同一脚本：

A 组：

~~~powershell
python scripts/validate_factor_lifecycle.py --data-dir ..\Alpha-Mining-Harness\data --candidate-pool experiment_inputs/A_seed_pool.json --records-dir lifecycles/A --output-records-dir lifecycles/validated/A --output-pool experiment_inputs/A_frozen.json --output-report results/A_validation.json
~~~

B 组：

~~~powershell
python scripts/validate_factor_lifecycle.py --data-dir ..\Alpha-Mining-Harness\data --candidate-pool experiment_inputs/B_prevalidation.json --records-dir lifecycles/B --output-records-dir lifecycles/validated/B --output-pool experiment_inputs/B_frozen.json --output-report results/B_validation.json
~~~

C 组：

~~~powershell
python scripts/validate_factor_lifecycle.py --data-dir ..\Alpha-Mining-Harness\data --candidate-pool experiment_inputs/C_candidates.json --include-nonactive --records-dir lifecycles/C --output-records-dir lifecycles/validated/C --output-pool experiment_inputs/C_frozen.json --output-report results/C_validation.json
~~~

D 组：

~~~powershell
python scripts/validate_factor_lifecycle.py --data-dir ..\Alpha-Mining-Harness\data --candidate-pool experiment_inputs/D_candidates.json --include-nonactive --records-dir lifecycles/D --output-records-dir lifecycles/validated/D --output-pool experiment_inputs/D_frozen.json --output-report results/D_validation.json
~~~

只有 ACTIVE 因子会进入冻结池。A/B/C/D 四组都必须经过此步骤；不能把旧版第三窗口验证后的快照直接用作 B。零个 ACTIVE 因子是可能的实验结果，不应通过降低阈值来“修复”。此时该组没有可用于最终模型评估的有效因子池。统一对照脚本仍会生成报告，将该组标记为 skipped，并跳过无法形成四组等量特征的 matched comparison；manifest 状态会是 `completed_with_skips`，不能把它解释成完整四组比较结论。

年度证据按出生日期之后的时间顺序追加。相同 period 和相同指标可安全重跑；同一 period 的指标发生变化会报错，避免静默改写证据。验证输出记录保存在独立目录，避免与原始 PROVISIONAL 生命周期记录混在一起。

## 8. 运行统一 A/B/C/D 对照

四份输入必须是经过同一 2017–2019 生命周期政策验证后导出的冻结因子池：

- A：experiment_inputs/A_frozen.json
- B：experiment_inputs/B_frozen.json
- C：experiment_inputs/C_frozen.json
- D：experiment_inputs/D_frozen.json

~~~powershell
python scripts/run_abcd_experiment.py --data-dir ..\Alpha-Mining-Harness\data --pool-a experiment_inputs/A_frozen.json --pool-b experiment_inputs/B_frozen.json --pool-c experiment_inputs/C_frozen.json --pool-d experiment_inputs/D_frozen.json --experiment-id abcd-v1-001 --output-root results/abcd --evaluation-mode both --n-jobs -1
~~~

程序会执行：

1. 对四份因子池和四个 Parquet 数据文件记录 SHA256；
2. 在 2017–2019 计算各因子的方向调整后 Mean Rank IC、HAC t、覆盖率等指标；
3. 仅按验证期指标选取四组相同数量的因子。默认匹配数量为四组中通过有效交易日数和覆盖率门槛的最小数量；
4. 使用相同标签、时间切分、purge、随机种子和 LightGBM 参数，分别评估全量因子池和等量因子池；
5. 输出模型指标、逐股票逐日期预测、匹配因子 ID、输入哈希、配置和代码 commit。

输出位于 results/abcd/abcd-v1-001/，主要包括：

- experiment_manifest.json：运行状态、输入哈希、配置、代码 commit 和已完成步骤；
- validation_metrics_A.json 至 validation_metrics_D.json：逐因子验证指标；
- matched_factor_selection.json：等量因子选择结果；
- A_full_metrics.json 等：每组全量池模型指标；
- A_full_predictions.parquet 等：逐股票、逐日期预测；
- comparison_summary.csv/json：四组最终汇总表。

如运行中失败，manifest 会保留 failed 状态、错误类型和已完成任务；已完成的模型结果不会被故意删除。重新运行请使用新的 experiment-id，不要覆盖失败实验的证据。

## 9. 结果解释边界

- 全量池结果比较各方法最终形成的池，但因子数量可能不同。
- 等量因子结果控制特征数量差异；因子只按 2017–2019 验证指标选择，不接触最终测试期。
- 模型 Rank IC 不等于可交易收益；当前主协议没有完整纳入交易成本、容量、市场冲击和组合约束。
- 2020–2026 是已经被探索性查看的 OOS，不得写成完全未见的盲测。A/B/C/D 候选池在 2015-12-31 冻结，2017–2019 只用于共同生命周期验证和等量因子匹配，不得进入研究员生成上下文。
- A/B/C/D 统一了最终下游模型，不代表旧版系统和新系统在模型调用成本、研究预算、候选生成次数上天然相等。报告必须同时列出实际候选数、评价次数、模型调用次数和实验偏离。
