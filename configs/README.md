# Configurations

当前只保留 D 阶段需要的多研究员配置模板：

- `multi_agent.example.yaml`：定义 D 实验的研究方向、研究简报和上下文引用。
- C 实验参数通过 `scripts/run_single_agent_round.py` 的命令行参数明确传入，不再维护另一份容易与入口脱节的通用实验 YAML。

模型 ID、凭据和本机路径不要写入仓库。实验时间边界、预算或筛选规则如需调整，应记录协议变更，不能在查看评估结果后静默修改。
