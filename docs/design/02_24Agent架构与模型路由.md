# 24 Agent 架构与模型路由

## 1. 编排方式

24 个岗位不是 24 个自由聊天机器人，而是受同一证据包、JSON 输出契约、预算和安全规则约束的工作节点。流水线按以下批次执行：

```text
[1]
[2,3,4,5,6] 并行
[7]
[8,9,10,11,12,13] 并行（准入后）
[14,15] 并行
[16,17,18] 并行
[19]
[20]
[21,22,23,24] 并行
```

每个节点落库：状态、路由、供应商、模型、开始/结束时间、延迟、输入/输出 Token、费用、摘要、结构化输出与错误。

## 2. 岗位表

| # | 岗位 | 责任 | 默认路由 |
|---:|---|---|---|
| 1 | 趋势雷达 | 真趋势/噪声、主题年龄、独立来源 | cheap |
| 2 | 证据审计员 | 原始出处、官方证据、时效 | audit |
| 3 | 催化映射员 | 事件→产业链→候选映射 | cheap |
| 4 | 风险反证员 | 反面证据、替代解释、证伪条件 | cheap |
| 5 | 机会窗口分析员 | 当日机会或 7–150 天确认 | cheap |
| 6 | 拥挤度审计员 | 同源转载、平台集中、热度风险 | cheap |
| 7 | 情报总监 | 是否值得付费深研，不给交易指令 | audit |
| 8 | 宏观分析师 | 流动性、利率、汇率、政策 | cheap |
| 9 | 行业分析师 | 供需、产能、价格、订单、库存 | research |
| 10 | 大盘分析师 | 指数/行业贝塔与独立行情 | audit |
| 11 | 技术分析师 | Python K 线图、形态和无效点 | vision |
| 12 | 资金分析师 | 成交、换手、龙虎榜、盘口 | cheap |
| 13 | 基本面分析师 | 一利五率、现金流、负债、研发 | cheap |
| 14 | 基本面研究员 | 官方文件与产业数据交叉验证 | research |
| 15 | 市场动能总监 | 方向、热度、动能衰减 | cheap |
| 16 | 系统性风险总监 | 政策、监管、减持、诉讼、周期 | audit |
| 17 | 组合风险总监 | ATR、止损、仓位、相关性、RR | cheap |
| 18 | 逆向机会分析师 | 左侧机会与价值陷阱 | contrarian |
| 19 | 投资决策总经理 | 买入候选/观望/否决 | decision |
| 20 | 巴菲特终审官 | 护城河、自由现金流、资本配置 | contrarian |
| 21 | 表现跟踪员 | 纸面/影子组合及基准超额 | cheap |
| 22 | 每日自审员 | 数据健康、过期证据、预算 | cheap |
| 23 | 月度复盘进化员 | 错过机会、误判和权重版本 | audit |
| 24 | 财务负责人 | 模型/数据预算及机会成本 | cheap |

完整定义位于 `config/agents.yaml`，可以改岗位说明、路由和单次预算上限。

## 3. 当前模型路由档案

`config/models.yaml` 将 Provider 定义与路由策略分离。当前
`active_route_profile: local_codex`，因此每个非 DEMO 岗位都走已登录
ChatGPT 的本地 Codex CLI：

| 路由 | 当前 Provider / 模型 | 适用任务 | 回退 |
|---|---|---|---|
| cheap | `local_codex` / `gpt-5.6-luna` | 大多数文本岗位 | 无 |
| kimi | `local_codex` / `gpt-5.6-luna` | 兼容保留的路由名 | 无 |
| audit | `local_codex` / `gpt-5.6-luna` | 证据审计、系统风险、月度复盘 | 无 |
| research | `local_codex` / `gpt-5.6-luna` | 长上下文交叉研究 | 无 |
| vision | `local_codex` / `gpt-5.6-luna` | K 线图视觉分析 | 无 |
| contrarian | `local_codex` / `gpt-5.6-luna` | 逆向审查与终审 | 无 |
| decision | `local_codex` / `gpt-5.6-luna` | 最终通盘权衡 | 无 |
| local | `local_codex` / `gpt-5.6-luna` | 本地只读分析 | 无 |
| demo | `deterministic-demo` | 无密钥可重复验收 | 无 |

`cloud_api` 档案完整保留稍后的云端分工：`cheap` 使用
DeepSeek，`audit/research/vision/contrarian` 使用 Kimi，
`decision/local` 使用 Codex，主要真实回退顺序为 DeepSeek → Kimi →
Codex。可修改 `active_route_profile` 或临时设置
`AIRADAR_MODEL_ROUTE_PROFILE=cloud_api` 切换；未显式切换时，云 API
不参与当前非 DEMO 路由。

## 4. 回退与失败策略

当前 `local_codex` 档案故意不设置 Mock 或云 API fallback。本地
Codex 不可用、超时或返回异常时，非 DEMO Agent 必须明确失败，
不能以合成输出或未经选择的云模型掩盖问题。

切换到 `cloud_api` 后，回退同时覆盖两类故障：

1. **解析阶段**：供应商未启用、系统钥匙串缺少 API Key、
   缺少 Base URL，或本地 `codex` 不可用；
2. **运行阶段**：超时、5xx、预览模型无权限、返回格式异常。

云端档案的主要真实回退顺序是 DeepSeek → Kimi → Codex。具体从每条路由的
`fallback` 开始；访问过的路由不会重复，因此不会形成无限循环。成功回退后，
响应的审计字段会记录请求路由、实际路由和前序失败原因。

`demo` 是最后的确定性 Mock 节点，仅 DEMO 模式或显式请求 `demo` 时允许。
非 DEMO 运行会跳过 Mock；所有真实 Provider 都不可用时，当前 Agent
明确失败，已完成节点仍保留。

## 5. 默认真实运行、速度档与 Codex 边界

项目默认 `app.demo_mode=false`，主数据库为独立的
`data/industry_radar_live.db`，不会播种 DEMO 信号或使用 Mock 行情。
`demo` 路由仍作为显式演示能力保留，但必须在隔离的 DEMO 配置与
数据库中使用。`pipeline.use_llm_in_demo=false` 仍确保显式 DEMO
不会自动调用真实模型。

默认 `fast` 档向当前所有路由的 Codex Luna 传递 low reasoning。
云端档案中，同一 `fast` 设置会关闭 DeepSeek/Kimi thinking，Kimi
即时模式温度为 0.6。
`balanced` / `thorough` 会提高推理强度，但不减少 Agent 或改写回退链。

本地 Codex Provider 复用已登录的 ChatGPT/Codex 身份，不需要项目保存
OpenAI API Key。它通过 `codex exec -` 从 stdin 读取提示，强制
`--ignore-user-config --ignore-rules --ephemeral --sandbox read-only`，不把个人配置、
执行规则或会话持久化带入 Provider 调用。

## 6. 结构化输出契约

所有岗位至少返回：

```json
{
  "summary": "面向人的简短结论",
  "facts": ["有证据支持的事实"],
  "unknowns": ["仍需补证的事项"],
  "confidence": 0
}
```

岗位可追加字段，例如：

- 情报总监：`admitted`, `missing_items`；
- 风险反证：`counter_evidence`, `falsifiers`；
- 决策总经理：`decision`, `entry_range`, `stop_price`, `position_pct`；
- 巴菲特终审：`moat`, `free_cash_flow`, `verdict`。

最终报告不直接相信决策模型给出的价格和仓位，而是用本地行情、ATR 和风险预算重新计算，再经过安全闸门。

## 7. 提示词安全边界

系统提示词明确要求：

- 不伪造公告、行情、财务数据或链接；
- 不把同源转载当交叉验证；
- 不把热度作为买入理由；
- 不隐藏不确定性；
- 不输出实盘执行动作；
- 不保存隐藏思维过程；
- 结论必须能够被后续证据证伪。

## 8. 自定义模型

新增供应商时实现 `LLMProvider.generate()`，返回统一的 `LLMResponse`。新增模型通常只需：

1. 在 `config/models.yaml` 增加 provider/model；
2. API Key 使用系统钥匙串；已支持的 DeepSeek/Kimi 可通过
   `scripts/manage_secrets.py` 管理；
3. `.env.local` 只保留 Base URL / `CODEX_CLI_PATH`，并设为 `0600`；
4. 在目标 `route_profiles` 档案中把某条 route 指向新模型；
5. 运行 `python scripts/check_config.py`；
6. 用演示候选进行一轮回放，检查 JSON 输出与费用台账。
