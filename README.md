<a id="readme-top"></a>

# AI Industry Radar · AI 产业雷达投研系统

<p align="center">
  <strong>PyQt6 desktop research workstation for evidence-led A-share industry tracking, multi-Agent review, paper portfolios, and auditable learning.</strong>
  <br />
  <strong>面向 A 股产业研究的 PyQt6 桌面工作站：证据驱动、24 Agent 审核、模拟组合与可审计学习。</strong>
</p>

<p align="center">
  <a href="#zh-cn">简体中文</a>
  ·
  <a href="#english">English</a>
</p>

> [!IMPORTANT]
> This repository is a research and paper-trading system, not a broker or an investment-advice service. It never sends live orders.<br>
> 本仓库用于研究与模拟交易，不是券商交易系统，也不构成投资建议；它不会发送实盘订单。

> [!NOTE]
> The links above switch between the two README translations. The current desktop UI itself is Chinese.<br>
> 上方链接用于切换 README 语言；当前桌面应用界面本身为中文。

---

<a id="zh-cn"></a>

## 简体中文

[English](#english) · [返回顶部](#readme-top)

### 目录

- [项目是什么](#zh-overview)
- [系统如何工作](#zh-workflow)
- [核心能力与桌面页面](#zh-capabilities)
- [24 Agent 与成本闸门](#zh-agents)
- [模型路由：本地 Codex 与云端档案](#zh-models)
- [真实数据、三时段调度与学习闭环](#zh-data)
- [安装与运行](#zh-install)
- [常用操作](#zh-usage)
- [真实闭环验收与测试](#zh-acceptance)
- [项目结构](#zh-structure)
- [安全、数据与合规边界](#zh-safety)
- [文档、贡献与许可证](#zh-community)

<a id="zh-overview"></a>

### 项目是什么

AI 产业雷达是一个本地运行的 A 股产业研究桌面工作站。它把新闻、公司披露、行情和用户导入的结构化信号，整理成可追溯的证据包，再经过事件聚类、拥挤度诊断、产业埋伏池、24 Agent 分层审查、风险计划和人工确认，形成研究报告、模拟组合与后续复盘记录。

项目依据仓库内两段视频逐字稿做了可运行的工程化重建，并吸收了第二阶段复盘后的纠偏：

- 热榜不是选股器，而是拥挤度与同源转载报警器；
- 研究重心从追逐热点转向产业上游、未来确认时刻、120 日低位和财务拐点；
- 未入选标的进入影子组合，用真实后续表现检查“错杀”和过度保守；
- 学习模块只提出版本化权重建议，未经人工审批不会改变生效规则。

这不是原作者私有仓库的字节级复制。视频未提供私有源码、完整提示词、数据库结构、券商网关或所谓 5.4 万条原始样本；这些内容没有被伪造。仓库中的 SQLite、Provider 适配、评分规则、线程编排、UI 和安全闸门属于为实现可运行系统而补充的工程设计。

当前默认配置是：

| 项目 | 默认值 | 含义 |
|---|---|---|
| 运行模式 | `app.demo_mode: false` | 不播种 DEMO 信号，不把 Mock 结果冒充真实研究 |
| 数据源 | AKShare + 本地导入 | AKShare 已启用；RSS、Tushare、Finnhub 等默认关闭 |
| 行情 | AKShare 的 Tencent 后端 | 真实 A 股与沪深 300 日线；前复权 |
| 模型档案 | `local_codex` | 所有非 DEMO Agent 路由到本机已登录的 Codex CLI |
| 默认模型 | `gpt-5.6-luna`，`low` | 模型名和可用性以本机 Codex 账户为准 |
| 交易 | 仅模拟盘 | 必须人工确认；没有券商下单实现 |
| 数据库 | `data/industry_radar_live.db` | 默认真实运行库，与显式 DEMO/验收库隔离 |

<a id="zh-workflow"></a>

### 系统如何工作

```mermaid
flowchart LR
    A[公司披露/新闻/行情/本地导入] --> B[事件聚类与证据去重]
    B --> C[来源独立性/热度/拥挤度]
    C --> D[产业埋伏池三道闸门]
    D --> E[1-7号 Agent 情报准入]
    E -->|未准入| F[8-20号 Agent 跳过]
    E -->|准入| G[分层深研/风控/终审]
    F --> H[21-24号 跟踪/复盘/预算]
    G --> H
    H --> I[人工确认]
    I --> J[模拟组合]
    D -->|被过滤| K[影子组合]
    J --> L[1/2/5/10/20/60日绩效]
    K --> L
    L --> M[版本化权重建议]
    M -->|人工审批| B
```

几个关键约束：

- 同主题且在默认 72 小时窗口内才考虑聚类；两条记录都有代码但代码冲突时禁止合并。
- 证据优先按规范化 URL 去重；没有 URL 时按“来源 + 标题 + 发布日期”去重。
- 最低官方证据、独立来源、三道产业闸门、证据时效、风险收益计划或终审不满足时，“买入候选”会降级为“观望”。
- 最终报告中的价格、ATR、止损与仓位约束由本地确定性代码重新计算，不直接照抄模型建议。
- 系统只保存结构化结论、事实、未知项、证伪条件和审计字段，不保存模型隐藏思维过程。

<a id="zh-capabilities"></a>

### 核心能力与桌面页面

系统不是单纯的 UI 壳，主要能力都有对应的服务、SQLite 表和测试：

- CSV、JSON、JSONL 本地导入，以及启用数据源的网络扫描；
- 保守事件聚类、证据去重、来源独立性、主题年龄、热度与拥挤度评分；
- 未来 7–150 天确认窗口、主题不过热、120 日价格低位三道闸门；
- 产业传导链、财务拐点、技术指标、K 线图、ATR、风险收益比与仓位预算；
- 24 Agent 分组并行、结构化 JSON 输出、失败可见、Token/费用/延迟审计；
- Markdown 与 JSON 报告导出；
- 模拟组合、自动影子组合、沪深 300 基准、超额收益与最大回撤；
- 1/2/5/10/20/60 个共同交易日窗口的幂等复盘与增量权重建议；
- 盘前、盘中、盘后三时段调度，以及跨实例幂等认领和结构化错误；
- 事件研究引擎支持下一交易日开盘、佣金、卖出印花税、双边滑点和防未来函数。当前桌面按钮运行的是明确标注的合成数据演示，不代表真实历史绩效。

桌面端共有 12 个页面：

| 页面 | 作用 |
|---|---|
| 总览 | 信号、候选、报告、预算、自动扫描时段与最近运行状态 |
| 信号与证据 | 扫描或导入信号，查看聚类、来源、官方标记、热度和拥挤度 |
| 24 Agent 流水线 | 选择候选，查看每个岗位的状态、摘要、模型、Token、费用与错误 |
| 产业埋伏池 | 查看三道闸门、综合评分、优先/观察/等待/不入池状态 |
| 产业传导链 | 展示需求、设备、上游零部件/耗材到报表确认的传导路径 |
| 研究报告 | 查看多空论据、证伪条件、风险计划、终审和完整 Agent 轨迹并导出 |
| 事件研究 | 运行合成数据诊断，验证事件研究算法与费用口径 |
| 模拟/影子组合 | 分开记录人工确认的模拟仓和被过滤候选对照组 |
| 确认日历 | 跟踪招标、开标、产能爬坡、合同负债和财报验证 |
| 复盘进化 | 查看绩效窗口、错过/误判事件、权重建议及人工激活 |
| 健康与预算 | 检查数据源、模型可用性、费用台账和月度预算使用率 |
| 模型与设置 | 查看当前路由、24 个岗位、速度档和不可绕过的安全配置 |

<a id="zh-agents"></a>

### 24 Agent 与成本闸门

这些岗位不是 24 个自由聊天机器人，而是共享同一证据包、JSON 输出契约和安全规则的工作节点。默认按以下批次执行：

```text
[1]
[2, 3, 4, 5, 6] 并行
[7]
[8, 9, 10, 11, 12, 13] 并行（通过准入后）
[14, 15] 并行
[16, 17, 18] 并行
[19]
[20]
[21, 22, 23, 24] 并行
```

| # | 岗位 | 主要职责 | 路由名 |
|---:|---|---|---|
| 1 | 趋势雷达 | 区分趋势、噪声、主题年龄和来源独立性 | cheap |
| 2 | 证据审计员 | 核对出处、时间、原始链接、官方证据与有效期 | audit |
| 3 | 催化映射员 | 把事件映射到产业链、受益/受损逻辑和候选 | cheap |
| 4 | 风险反证员 | 寻找反面证据、替代解释、障碍和证伪条件 | cheap |
| 5 | 机会窗口分析员 | 判断是否当天处理或等待 7–150 天确认 | cheap |
| 6 | 拥挤度与来源独立性审计员 | 识别同源转载、平台集中和主题过热 | cheap |
| 7 | 情报总监 | 只决定是否值得进入付费深研，不给交易指令 | audit |
| 8 | 宏观分析师 | 流动性、利率、汇率、信用和政策环境 | cheap |
| 9 | 行业分析师 | 供需、产能、价格、订单、库存和传导链 | research |
| 10 | 大盘分析师 | 指数/行业贝塔、相对强弱和独立行情 | audit |
| 11 | 技术分析师 | 阅读 Python 生成的 K 线图、位置和无效点 | vision |
| 12 | 资金分析师 | 成交、换手、资金和故事所处阶段 | cheap |
| 13 | 基本面分析师 | 盈利、现金流、负债、研发和估值初评 | cheap |
| 14 | 基本面研究员 | 交叉核验年报、公告、订单和产业数据 | research |
| 15 | 市场动能总监 | 综合价格、成交、行业强弱和动能衰减 | cheap |
| 16 | 系统性风险总监 | 政策、监管、诉讼、减持、质押和周期风险 | audit |
| 17 | 组合风险总监 | ATR、止损、风险收益比、仓位和行业暴露 | cheap |
| 18 | 逆向机会分析师 | 检查过度悲观、左侧机会和价值陷阱 | contrarian |
| 19 | 投资决策总经理 | 只输出买入候选、观望或否决 | decision |
| 20 | 巴菲特终审官 | 复核商业模式、护城河、自由现金流和资本配置 | contrarian |
| 21 | 表现跟踪员 | 跟踪模拟/影子组合、回撤和基准超额 | cheap |
| 22 | 每日自审员 | 检查数据健康、证据过期、任务失败和预算 | cheap |
| 23 | 月度复盘进化员 | 识别错过、误判并提出版本化规则权重 | audit |
| 24 | 财务负责人 | 记录模型/数据成本和过度保守的机会成本 | cheap |

#### 成本闸门实际怎样工作

1. 先执行 1–6 号低成本情报与证据岗位，再由 7 号情报总监返回结构化布尔字段 `admitted`。
2. 只有 `admitted` 字段严格为 `true`，并且候选状态不是“不入池”，才会进入 8–20 号深研、风控、决策和终审。
3. 未准入时，8–20 号共 13 个岗位不会调用模型；系统仍为它们写入“跳过”审计记录及原因，然后继续执行 21–24 号跟踪、复盘和预算岗位。
4. `admitted` 缺失、类型错误或必要 Agent 失败都会显式终止流水线，不会被解释为批准。

因此，所谓“24 Agent 完整记录”不等于每次都发生 24 次模型调用。它保证 24 个岗位均有可审计状态，同时避免对低质量或不合格候选继续消耗深研调用。

`config/agents.yaml` 中的单次预算字段、`config/default.yaml` 中默认 ¥1,500 月度预算与 75% 告警值，以及 SQLite 费用台账用于成本可见性和运维判断。当前实现不应被理解为云厂商侧的强制账单封顶；模型单价默认是 0，启用计费 API 前必须按自己的实时账单价格填写，否则人民币费用只能作为不完整台账。财务负责人也无权因为“预算闲置”强迫交易。

<a id="zh-models"></a>

### 模型路由：本地 Codex 与云端档案

Provider 定义与路由策略位于 [`config/models.yaml`](config/models.yaml)，二者相互分离。

#### 默认：`local_codex`

- `cheap`、`kimi`、`audit`、`research`、`vision`、`contrarian`、`decision`、`local` 全部解析为 `local_codex / gpt-5.6-luna`。
- 复用本机 Codex CLI 已登录的 ChatGPT 身份，不要求项目保存新的 OpenAI API Key。
- Provider 通过标准输入调用 `codex exec`，固定加入 `--ignore-user-config`、`--ignore-rules`、`--ephemeral` 和 `--sandbox read-only`。
- 只有明确声明需要联网检索的岗位才加入 Codex `--search`；其他岗位不自动开启检索。
- 当前档案没有云 API 或 Mock 回退。Codex 不可用、超时或结构化输出无效时，非 DEMO 流程会明确失败。

启动前检查：

```bash
codex login status
codex --version
```

默认 `fast` 速度档是 1,600 最大输出 Token、75 秒超时、`low` 推理强度；`balanced` 和 `thorough` 分别提高输出上限、超时与推理强度，但不会减少 Agent 或修改回退链。

#### 可选：`cloud_api`

仓库保留一个显式云端档案：大部分廉价任务交给配置中的 DeepSeek，审计/研究/视觉/逆向任务交给 Kimi，最终决策仍可使用本地 Codex，并按配置回退。`deepseek-v4-pro` 与 `kimi-k3` 是当前 YAML 中的模型标识；启用前应核对自己账户所在地区、权限、模型 ID、接口行为和最新价格。

临时切换单次进程：

```bash
AIRADAR_MODEL_ROUTE_PROFILE=cloud_api python run.py
```

或把 `active_route_profile` 改为 `cloud_api` 后重启。非 DEMO 模式即使走到 `demo` fallback 也会拒绝 Mock，不会用合成内容掩盖真实 Provider 故障。

DeepSeek 与 Moonshot/Kimi 密钥应交互式保存到操作系统钥匙串，service 固定为 `ai-industry-radar`：

```bash
python scripts/manage_secrets.py set DEEPSEEK_API_KEY
python scripts/manage_secrets.py set MOONSHOT_API_KEY
python scripts/manage_secrets.py status
```

`status` 只显示是否存在及来源，不显示值。删除凭据：

```bash
python scripts/manage_secrets.py delete DEEPSEEK_API_KEY
python scripts/manage_secrets.py delete MOONSHOT_API_KEY
```

不要把真实密钥写入 YAML、README、数据库、日志或 `.env.local`。`.env.local` 只建议保存非敏感 Base URL 与 CLI 路径：

```dotenv
DEEPSEEK_BASE_URL=https://api.deepseek.com
MOONSHOT_BASE_URL=https://api.moonshot.cn/v1
CODEX_CLI_PATH=codex
```

macOS/Linux 上执行 `chmod 600 .env.local`。Qwen、Gemini、Anthropic、OpenAI Responses 和 Ollama 的适配器仍保留，但默认未启用，也不参与当前默认路由。

<a id="zh-data"></a>

### 真实数据、三时段调度与学习闭环

#### 数据链路

默认启用的 AKShare 适配器：

- 使用 `stock_notice_report` 获取近期上市公司披露聚合线索；
- 只保留带可识别 A 股代码并匹配 AI 产业关键词的记录；
- 对容易误命中的裸“存储”使用上下文规则过滤；
- 使用 Tencent 后端的 `stock_zh_a_hist_tx` 获取个股与沪深 300 日线；
- 输出 K 线时采用前复权 `qfq` 口径。

AKShare 披露链接属于第三方聚合页，因此系统故意把证据保存为 `official=false`。它可以作为线索，不能冒充交易所或公司官方原文；形成研究判断前，应补齐可核验的官方链接和独立来源。

本地导入支持 CSV、JSON、JSONL；推荐保留标题、主题、代码、公司、来源、发布时间、URL、`official`、`independent_group` 与质量评分。完整字段见 [数据导入格式](docs/04_数据导入格式.md)。

Tushare、Finnhub、NewsNow、RSS、Google Custom Search 和 Serper 为可选适配；它们默认不参与当前 A 股闭环。启用任何外部源前，使用者需要自行确认许可证、调用条款、稳定性和凭据权限。

#### 三时段自动调度

桌面应用运行期间，默认按 Asia/Shanghai 时区检查：

| 时段 | 时间 | 默认动作 |
|---|---:|---|
| 盘前 | 08:30 | 扫描/重筛、影子同步、绩效更新、最多深研 1 个合格候选 |
| 盘中 | 12:05 | 同上 |
| 盘后 | 16:20 | 同上 |

每 30 秒轮询一次，错过后 45 分钟内允许补跑；SQLite 以“交易日 + 时段”原子认领，避免同一进程或多个实例重复执行。单个数据源、影子仓位、绩效或候选研究失败会写入结构化错误，其他可用工作可继续，整轮标记为“部分失败”。

边界同样明确：

- 应用关闭后，内置 `QTimer` 不再运行；
- 默认交易日判断只排除周末，不包含完整交易所休市日历；
- 无人值守生产部署需自行配置常驻服务和权威交易日历；
- 非 DEMO 扫描排除 Mock 和本地演示源；真实源异常或本轮无记录时会抑制自动深研；
- 当前每个时段最多研究 1 个状态以“产业埋伏池”开头的候选。

#### 影子组合与学习

- 人工确认的“买入候选”只能写入本地模拟组合，不发送订单。
- 所有被过滤候选可自动进入影子组合；同一候选或代码不会重复创建未平仓影子仓位。
- 两本组合都记录现价、沪深 300 基准、收益、超额收益与持有以来最大回撤。
- 在第 1/2/5/10/20/60 个共同交易日，各窗口只生成一次绩效复盘。
- 未入选后明显跑赢基准记录为“错过机会”，入选后明显跑输记录为“误判”，其余是中性样本。
- 新样本只生成有步长限制的 `proposed` 权重版本；必须在“复盘进化”页面人工激活后才成为 `active` 并重新筛选。

非 DEMO 的研究 K 线、影子建仓和绩效学习缺少真实行情时会返回错误，不会静默回退到合成行情。

<a id="zh-install"></a>

### 安装与运行

支持 Python 3.10、3.11、3.12、3.13。安装脚本会拒绝其他版本，并在已有 `.venv` 不兼容时重建环境。

#### macOS

```bash
git clone https://github.com/anyuzhe/ai_industry_radar_pyqt.git
cd ai_industry_radar_pyqt
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install -r requirements-live.txt
python run.py
```

也可以运行 `scripts/setup_macos_m1.command` 安装，再用 `scripts/run_macos.command` 启动。M1/16 GB 可以运行本桌面工程；默认 Codex 路由不在本机加载模型权重。

#### Windows 10/11

```bat
git clone https://github.com/anyuzhe/ai_industry_radar_pyqt.git
cd ai_industry_radar_pyqt
py -3.12 -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install -r requirements-live.txt
python run.py
```

也可以使用 `scripts\setup_windows.bat` 和 `scripts\run_windows.bat`。安装脚本会在 3.13 到 3.10 中选择可用解释器。

首次默认启动会创建或使用 `data/industry_radar_live.db`，不会写入合成信号。AKShare 是默认启用的网络源，所以完整默认运行需要 `requirements-live.txt`。若只想浏览界面，仍可启动，但真实扫描、行情或研究会在依赖/登录缺失时明确报错。

<a id="zh-usage"></a>

### 常用操作

扫描最近 48 小时已启用的真实网络源：

```bash
python scripts/run_live_scan.py --since-hours 48
```

适合 cron/任务计划程序的严格退出码：

```bash
python scripts/run_live_scan.py \
  --since-hours 48 \
  --fail-on-source-error \
  --fail-if-empty \
  --fail-if-no-records
```

运行隔离的“真实数据 + 本地 Codex”单候选验收：

```bash
python scripts/run_live_pipeline.py --config config/live_test.yaml
```

该命令会检查非 DEMO、安全标志、全部 Agent 是否路由到本地 Codex、Codex 是否就绪、是否有真实源与记录、是否产生完整 24 条 Agent 状态，以及输出 Provider 是否全为 `local_codex`。它永远不会发送券商订单。

导入自己的信号：打开“信号与证据” → “导入 CSV / JSON”，选择 `.csv`、`.json` 或 `.jsonl`。示例文件位于 [`data/demo/`](data/demo/)。

可选 DEMO 必须使用独立覆盖配置和独立数据库，不能只对默认真实库设置 `AIRADAR_DEMO_MODE=true`。例如自行创建一个不提交的本地覆盖文件：

```yaml
app:
  demo_mode: true
  database_path: "data/industry_radar_demo_local.db"
  export_dir: "exports/demo_local"
  log_dir: "logs/demo_local"

pipeline:
  use_llm_in_demo: false
```

然后运行：

```bash
python run.py --config /path/to/demo.local.yaml
```

显式 DEMO 默认使用确定性 Mock 模型和合成行情，只验证流程与算法，不消耗真实模型额度，也不代表真实市场表现。

<a id="zh-acceptance"></a>

### 真实闭环验收与测试

#### 已记录的真实验收快照

[构建与验收报告](docs/07_构建与验收报告.md)记录了 2026-08-30 使用隔离配置 `config/live_test.yaml` 的一次有效闭环：

- AKShare 经关键词和误命中过滤后保留 5 条带代码的上市公司披露信号；
- 宽泛裸“存储”误命中被过滤，由 `688515` 芯片设计事件补位；
- 行情来自 Tencent 后端的真实 A 股与沪深 300 日线；
- 24 条 Agent 状态中，11 条由 `local_codex / gpt-5.6-luna` 完成，13 条因情报总监未准入而按成本闸门跳过；
- 最终结论为“观望”，券商订单数为 0；
- 复扫结果为 `inserted=0 / merged=5 / skipped_duplicates=5`，验证幂等合并与重复过滤；
- AKShare 聚合证据保持 `official=false`。

这是一份采集、路由、审计和安全闭环的历史验收记录，不是收益证明，也不保证上游 API、市场数据或模型在未来每次运行都返回相同结果。重新运行验收需要可用网络、AKShare 上游接口和已登录且有对应模型权限的 Codex CLI。

#### 自动检查

安装开发依赖并运行测试：

```bash
pip install -e ".[dev]"
python -m pytest -ra
```

检查配置：

```bash
python scripts/check_config.py
```

一键交付自检会检查结构、24 Agent 数量、12 个页面、安全标志、密钥特征、Python 语法、模型路由和 pytest：

```bash
python scripts/verify_delivery.py
```

无显示环境的 Qt 冒烟测试：

```bash
QT_QPA_PLATFORM=offscreen python run.py \
  --smoke-test \
  --screenshot exports/smoke.png
```

测试覆盖聚类/去重、产业闸门、非 DEMO Mock 禁止、模型回退、Codex CLI 只读参数与脱敏、自动调度互斥/幂等、事件研究、防未来函数、模拟/影子组合、绩效窗口、增量学习、SQLite、服务集成和 UI 静态/窗口冒烟。

<a id="zh-structure"></a>

### 项目结构

```text
ai_industry_radar_pyqt/
├── app/
│   ├── agents/          # 24 Agent 定义加载、提示词与执行器
│   ├── analytics/       # 拥挤度、产业闸门、技术/财务、风险、事件研究
│   ├── core/            # YAML 配置、环境、系统钥匙串、SQLite、日志
│   ├── data/            # AKShare/可选数据源/本地导入/显式 DEMO
│   ├── domain/          # Pydantic 领域模型
│   ├── llm/             # Codex CLI、云 API 和 Ollama Provider
│   ├── orchestration/   # 24 Agent 流水线、成本准入、自动调度
│   ├── services/        # 信号、报告、组合、绩效、学习、健康与通知
│   └── ui/              # PyQt6 主窗口、12 个页面、主题和 Worker
├── config/              # 默认配置、模型路由、数据源、Agent、产业链
├── data/demo/           # 本地导入格式示例
├── docs/                # 快速开始、手册、设计、合规与验收报告
├── scripts/             # 安装、启动、扫描、验收、密钥和交付检查
├── tests/               # 单元、集成、运行安全和 UI 测试
├── requirements.txt
├── requirements-live.txt
├── pyproject.toml
└── run.py
```

运行时数据库、日志和导出物默认被 `.gitignore` 排除。研究数据可能包含受许可限制或敏感的信息，不应因为“方便复现”就直接提交。

<a id="zh-safety"></a>

### 安全、数据与合规边界

默认不可绕过的安全方向：

- `paper_trading_only: true`；
- `broker_execution_enabled: false`；
- `require_human_approval: true`；
- 没有官方证据、至少两个独立来源、完整三道闸门、有效证据和风险计划时，买入候选自动降级；
- 报告加入模拟组合前必须再次人工确认价格和数量；
- 非 DEMO 模型、研究行情、影子组合与绩效学习禁止静默回退到 Mock；
- 不保存隐藏思维过程，不把模型输出当作来源，不允许伪造证据；
- 飞书适配仅发送研究摘要和安全提示，不是券商交易通道。

生产使用者仍需自行完成：

1. AKShare、Tencent 及所有外部数据/模型的许可、条款和再分发审查；
2. 交易所或公司官方原文补证，以及公告真实可得时间核验；
3. 复权口径、停牌、涨跌停、退市、税费、幸存者偏差和权威休市日历处理；
4. 网页提示注入、恶意内容、个人信息、日志和备份安全评估；
5. 投资咨询、荐股、自动交易及所在司法辖区的法律合规审查；
6. 若未来开发实盘能力，必须采用独立券商网关、订单幂等与非 LLM 的硬风控；本项目当前没有这些实现。

<a id="zh-community"></a>

### 文档、贡献与许可证

推荐阅读：

- [快速开始](docs/01_快速开始.md)
- [用户操作手册](docs/02_用户操作手册.md)
- [安全与合规](docs/03_安全与合规.md)
- [数据导入格式](docs/04_数据导入格式.md)
- [验收清单](docs/05_验收清单.md)
- [模型与接口核验](docs/06_模型与接口核验.md)
- [构建与验收报告](docs/07_构建与验收报告.md)
- [24 Agent 架构与模型路由](docs/design/02_24Agent架构与模型路由.md)
- [数据源接入与证据规范](docs/design/03_数据源接入与证据规范.md)
- [回测与自我学习方法](docs/design/04_回测与自我学习方法.md)
- [逐字稿与校勘材料](docs/transcripts/)

欢迎提交 Issue 或 Pull Request。建议：

1. 从 `main` 创建范围清晰的分支；
2. 不提交 API Key、Token、`.env.local`、运行数据库、未经授权的数据或模型输出中的敏感内容；
3. 对算法、路由、安全闸门或数据库变更补充测试和中英文文档；
4. 运行 `python scripts/verify_delivery.py` 后再提交。

本项目采用 [GNU GPL v3.0 only](LICENSE)。PyQt6 及其他依赖保留各自许可证；分发闭源二进制前请阅读 [第三方许可证说明](THIRD_PARTY_LICENSES.md)，并根据实际发布方式完成法律审核。

#### 免责声明

本项目只用于软件工程、研究流程管理、事件研究和模拟交易，不构成证券投资咨询、荐股、收益承诺或任何买卖邀请。视频中的样本与收益数字是原作者自述；仓库内演示数据为合成数据。使用任何真实结果前，请独立核验证据、数据许可、市场规则和风险。

[English](#english) · [返回顶部](#readme-top)

---

<a id="english"></a>

## English

[简体中文](#zh-cn) · [Back to top](#readme-top)

### Contents

- [What this project is](#en-overview)
- [How the system works](#en-workflow)
- [Core capabilities and desktop pages](#en-capabilities)
- [The 24 Agents and the cost gate](#en-agents)
- [Model routing: local Codex and the cloud profile](#en-models)
- [Live data, three-session scheduling, and learning](#en-data)
- [Installation and startup](#en-install)
- [Common operations](#en-usage)
- [Live acceptance and tests](#en-acceptance)
- [Repository layout](#en-structure)
- [Safety, data, and compliance boundaries](#en-safety)
- [Documentation, contributing, and license](#en-community)

<a id="en-overview"></a>

### What this project is

AI Industry Radar is a locally run desktop workstation for A-share industry research. It turns news, company disclosures, market prices, and user-imported structured signals into traceable evidence packages. Those packages pass through event clustering, crowding diagnostics, an “ambush pool,” layered review by 24 Agents, deterministic risk planning, and human confirmation before becoming research reports, paper positions, and review records.

The repository is a runnable engineering reconstruction based on two video transcripts included in the project. It also incorporates the corrections described in the second-stage retrospective:

- hot lists are crowding and source-copying alarms, not a stock picker;
- the research focus moves upstream toward future confirmation events, 120-day low zones, and financial inflections;
- rejected candidates enter a shadow portfolio so later evidence can reveal false negatives and excessive conservatism;
- learning only creates versioned weight proposals; no rule becomes active without human approval.

This is not a byte-for-byte copy of the original creator's private repository. The videos did not provide private source code, full prompts, a database schema, a broker gateway, or the claimed private 54,000-sample dataset. This project does not fabricate them. Its SQLite schema, provider adapters, scoring rules, threading, UI, and safety gates are engineering work added to make the documented ideas executable.

The current defaults are:

| Area | Default | Meaning |
|---|---|---|
| Mode | `app.demo_mode: false` | No DEMO signal seeding and no Mock output presented as live research |
| Data | AKShare + local imports | AKShare is enabled; RSS, Tushare, Finnhub, and others are disabled |
| Prices | AKShare's Tencent backend | Live A-share and CSI 300 daily bars, forward adjusted |
| Route profile | `local_codex` | Every non-DEMO Agent route uses the authenticated local Codex CLI |
| Model | `gpt-5.6-luna` with `low` effort | Availability depends on the local Codex account |
| Trading | Paper only | Human confirmation is mandatory; there is no broker-order implementation |
| Database | `data/industry_radar_live.db` | Separate from explicit DEMO and acceptance databases |

<a id="en-workflow"></a>

### How the system works

```mermaid
flowchart LR
    A[Disclosures/news/prices/local imports] --> B[Event clustering and evidence deduplication]
    B --> C[Source independence/heat/crowding]
    C --> D[Three ambush-pool gates]
    D --> E[Agents 1-7 intelligence admission]
    E -->|Rejected| F[Agents 8-20 skipped]
    E -->|Admitted| G[Layered research/risk/final review]
    F --> H[Agents 21-24 tracking/review/budget]
    G --> H
    H --> I[Human confirmation]
    I --> J[Paper portfolio]
    D -->|Filtered| K[Shadow portfolio]
    J --> L[1/2/5/10/20/60-day performance]
    K --> L
    L --> M[Versioned weight proposal]
    M -->|Human approval| B
```

Important constraints:

- Events are considered for clustering only when their normalized theme matches and they fall within the default 72-hour window. If both records have symbols and those symbols conflict, they cannot merge.
- Evidence is deduplicated by normalized URL when possible, otherwise by source, title, and publication date.
- A “buy candidate” is downgraded to “watch” when minimum official evidence, independent sources, all three industry gates, freshness, the risk plan, or final review is insufficient.
- Entry, ATR, stop, and position constraints in the final report are recalculated by deterministic local code rather than copied directly from a model.
- The database stores structured conclusions, facts, unknowns, falsifiers, and audit fields. It does not store hidden chain of thought.

<a id="en-capabilities"></a>

### Core capabilities and desktop pages

The application is more than a UI shell. Its main features have service implementations, SQLite persistence, and tests:

- CSV, JSON, and JSONL imports plus scans of enabled network sources;
- conservative event clustering, evidence deduplication, source independence, theme age, heat, and crowding scores;
- three ambush-pool gates: a confirmation event 7–150 days ahead, a theme that is not overheated, and a low percentile within the last 120 days;
- industry transmission chains, financial inflection scoring, technical indicators, candlestick charts, ATR, risk/reward, and position budgets;
- batched 24-Agent orchestration, structured JSON contracts, visible failures, and model/token/cost/latency auditing;
- Markdown and JSON report export;
- separate paper and automatic shadow portfolios with CSI 300 benchmark return, excess return, and maximum drawdown;
- idempotent reviews on the 1st, 2nd, 5th, 10th, 20th, and 60th common trading sessions, followed by incremental weight proposals;
- pre-market, intraday, and post-market scheduling with cross-instance claims and structured errors;
- an event-study engine with next-session-open entry, commission, sell-side stamp duty, round-trip slippage, and anti-lookahead handling. The current desktop button runs an explicitly labeled synthetic demonstration, not a real historical performance claim.

The desktop application has 12 pages:

| Page | Purpose |
|---|---|
| Dashboard | Signals, candidates, reports, budget, scheduled sessions, and recent execution state |
| Signals & Evidence | Scan/import signals and inspect clusters, sources, official flags, heat, and crowding |
| 24-Agent Pipeline | Select a candidate and inspect every role's status, summary, model, tokens, cost, and error |
| Industry Ambush Pool | Inspect the three gates, total score, and priority/watch/wait/rejected state |
| Industry Chain | Show transmission from demand to equipment, upstream parts/consumables, and financial confirmation |
| Research Reports | Read bull/bear evidence, falsifiers, risk plan, final review, and Agent trace; export Markdown/JSON |
| Event Study | Run a synthetic diagnostic to verify event-study mechanics and fee accounting |
| Paper/Shadow Portfolio | Separate human-approved paper positions from the rejected-candidate control group |
| Confirmation Calendar | Track tenders, awards, capacity ramp, contract liabilities, and financial reports |
| Review & Evolution | Inspect performance windows, missed/mistaken cases, proposals, and human activation |
| Health & Budget | Inspect data-source health, model availability, the cost ledger, and monthly budget utilization |
| Models & Settings | Inspect active routes, all 24 roles, speed profiles, and non-bypassable safety settings |

<a id="en-agents"></a>

### The 24 Agents and the cost gate

These are not 24 unconstrained chatbots. They are workflow nodes sharing the same evidence package, JSON output contract, and safety policy. The default batches are:

```text
[1]
[2, 3, 4, 5, 6] in parallel
[7]
[8, 9, 10, 11, 12, 13] in parallel (after admission)
[14, 15] in parallel
[16, 17, 18] in parallel
[19]
[20]
[21, 22, 23, 24] in parallel
```

| # | Role | Primary responsibility | Route |
|---:|---|---|---|
| 1 | Trend Radar | Separate trends from noise; assess theme age and source independence | cheap |
| 2 | Evidence Auditor | Verify origin, time, original links, official evidence, and freshness | audit |
| 3 | Catalyst Mapper | Map events to industry-chain effects and candidates | cheap |
| 4 | Counter-evidence Analyst | Find opposing evidence, alternative explanations, obstacles, and falsifiers | cheap |
| 5 | Opportunity-window Analyst | Decide whether action is time-sensitive or awaits a 7–150-day confirmation | cheap |
| 6 | Crowding & Independence Auditor | Detect copied reporting, platform concentration, and overheating | cheap |
| 7 | Intelligence Director | Decide only whether paid research is warranted; never issue a trade | audit |
| 8 | Macro Analyst | Liquidity, rates, FX, credit, and policy conditions | cheap |
| 9 | Industry Analyst | Supply/demand, capacity, prices, orders, inventory, and transmission | research |
| 10 | Market Analyst | Index/industry beta, relative strength, and idiosyncratic movement | audit |
| 11 | Technical Analyst | Read Python-generated charts, location, and invalidation points | vision |
| 12 | Capital-flow Analyst | Volume, turnover, capital attention, and narrative stage | cheap |
| 13 | Fundamental Analyst | Earnings, cash flow, debt, R&D, and valuation screening | cheap |
| 14 | Fundamental Researcher | Cross-check reports, disclosures, orders, and industry data | research |
| 15 | Momentum Director | Combine price, volume, relative strength, crowding, and decay | cheap |
| 16 | Systemic-risk Director | Policy, regulation, litigation, selling, pledges, and cycle risks | audit |
| 17 | Portfolio-risk Manager | ATR, stop, risk/reward, position cap, and industry exposure | cheap |
| 18 | Contrarian Analyst | Test excessive pessimism, left-tail opportunities, and value traps | contrarian |
| 19 | Investment Decision Manager | Return only buy candidate, watch, or reject | decision |
| 20 | Buffett-style Final Reviewer | Review business quality, moat, free cash flow, and capital allocation | contrarian |
| 21 | Performance Tracker | Track paper/shadow returns, drawdown, and benchmark-relative performance | cheap |
| 22 | Daily Auditor | Check source health, stale evidence, failed jobs, and budget | cheap |
| 23 | Monthly Evolution Analyst | Identify misses/mistakes and propose versioned rule weights | audit |
| 24 | CFO | Track model/data costs and the opportunity cost of over-conservatism | cheap |

#### What the cost gate actually does

1. Roles 1–6 perform the lower-cost intelligence and evidence checks. Role 7 then returns a typed boolean `admitted` field.
2. Roles 8–20 run only when the `admitted` field is exactly `true` and the candidate is not in the “rejected” state.
3. If admission fails, those 13 roles make no model calls. The system writes a “skipped” audit record and reason for each one, then continues with roles 21–24.
4. A missing or incorrectly typed `admitted` field, or failure of a required Agent, stops the pipeline visibly and is never interpreted as permission to spend.

Consequently, a complete set of 24 Agent records does not mean 24 model calls occur on every run. It means every role has an auditable state while expensive calls are avoided for weak or ineligible candidates.

Per-role budget metadata in `config/agents.yaml`, the default ¥1,500 monthly budget and 75% alert threshold in `config/default.yaml`, and the SQLite ledger provide cost visibility and operational guidance. They must not be described as a provider-side billing hard cap. Model prices default to zero; before enabling metered APIs, enter the current prices from your own account or CNY totals will be incomplete. The CFO role is also prohibited from forcing a trade merely because budget is unused.

<a id="en-models"></a>

### Model routing: local Codex and the cloud profile

Provider definitions and routing policy are separated in [`config/models.yaml`](config/models.yaml).

#### Default: `local_codex`

- `cheap`, `kimi`, `audit`, `research`, `vision`, `contrarian`, `decision`, and `local` all resolve to `local_codex / gpt-5.6-luna`.
- It reuses the ChatGPT identity already authenticated in the local Codex CLI; the project does not need to store a new OpenAI API key.
- The provider sends the prompt over stdin to `codex exec` and always uses `--ignore-user-config`, `--ignore-rules`, `--ephemeral`, and `--sandbox read-only`.
- Codex `--search` is enabled only for roles explicitly marked as requiring web search.
- This profile has no cloud or Mock fallback. A missing CLI, timeout, or invalid structured response fails visibly in non-DEMO mode.

Check the local login before running research:

```bash
codex login status
codex --version
```

The default `fast` speed profile uses at most 1,600 output tokens, a 75-second timeout, and `low` reasoning effort. `balanced` and `thorough` raise limits and effort; they do not remove Agents or rewrite fallback chains.

#### Optional: `cloud_api`

An explicit cloud profile is preserved. Most lower-cost routes use the configured DeepSeek provider; audit, research, vision, and contrarian routes use Kimi; final decisions can remain on local Codex, with configured fallback chains. `deepseek-v4-pro` and `kimi-k3` are identifiers in the current YAML. Before enabling them, verify regional availability, account permission, model IDs, request behavior, and current prices.

Switch for one process:

```bash
AIRADAR_MODEL_ROUTE_PROFILE=cloud_api python run.py
```

Alternatively, change `active_route_profile` to `cloud_api` and restart. Non-DEMO mode rejects Mock even if a route eventually names `demo` as a fallback.

Store DeepSeek and Moonshot/Kimi credentials interactively in the OS keyring under service `ai-industry-radar`:

```bash
python scripts/manage_secrets.py set DEEPSEEK_API_KEY
python scripts/manage_secrets.py set MOONSHOT_API_KEY
python scripts/manage_secrets.py status
```

`status` reports presence and source, never the secret value. To remove credentials:

```bash
python scripts/manage_secrets.py delete DEEPSEEK_API_KEY
python scripts/manage_secrets.py delete MOONSHOT_API_KEY
```

Never place real secrets in YAML, documentation, the database, logs, or `.env.local`. Keep only non-sensitive base URLs and the CLI path there:

```dotenv
DEEPSEEK_BASE_URL=https://api.deepseek.com
MOONSHOT_BASE_URL=https://api.moonshot.cn/v1
CODEX_CLI_PATH=codex
```

On macOS/Linux, run `chmod 600 .env.local`. Qwen, Gemini, Anthropic, OpenAI Responses, and Ollama adapters remain available for extension but are disabled and absent from the default route.

<a id="en-data"></a>

### Live data, three-session scheduling, and learning

#### Data path

The enabled-by-default AKShare adapter:

- reads recent aggregated company disclosures through `stock_notice_report`;
- keeps records with recognizable A-share symbols that match AI-industry keywords;
- applies contextual rules to suppress false positives from the bare Chinese word for “storage”;
- obtains stock and CSI 300 daily prices through Tencent-backed `stock_zh_a_hist_tx`;
- requests forward-adjusted (`qfq`) bars for charting.

AKShare disclosure URLs are third-party aggregation pages, so the system deliberately stores this evidence as `official=false`. It is a lead, not an exchange or company primary source. Add verifiable official originals and independent sources before relying on the finding.

Local imports support CSV, JSON, and JSONL. Preserve title, theme, symbol, company, source, publication time, URL, `official`, `independent_group`, and a quality score when possible. See [Data import format](docs/04_数据导入格式.md).

Tushare, Finnhub, NewsNow, RSS, Google Custom Search, and Serper are optional adapters and are not part of the current default A-share loop. Before enabling any external source, review its license, terms, stability, and credential scope.

#### Three scheduled sessions

While the desktop process is running, the scheduler checks in Asia/Shanghai time:

| Session | Time | Default work |
|---|---:|---|
| Pre-market | 08:30 | Scan/rescore, sync shadows, update performance, and research at most one eligible candidate |
| Intraday | 12:05 | Same |
| Post-market | 16:20 | Same |

It polls every 30 seconds and permits a 45-minute catch-up window. SQLite atomically claims each “trading date + session” so repeated calls and multiple instances cannot execute the same slot twice. A failed source, shadow position, performance item, or individual research job is stored as a structured error; other viable work continues and the slot becomes a partial failure.

Boundaries:

- the internal `QTimer` stops when the application closes;
- the default trading-day predicate excludes weekends only, not the complete exchange holiday calendar;
- unattended production use needs an external process supervisor and an authoritative exchange calendar;
- non-DEMO scans exclude Mock and local-demo sources; source failures or an empty live scan suppress automatic deep research;
- each session currently researches at most one candidate whose state starts with the Chinese label for “industry ambush pool.”

#### Shadow portfolio and learning

- A human-confirmed buy candidate can be recorded only in the local paper portfolio; no order is transmitted.
- Every filtered candidate can enter the shadow portfolio automatically. Open shadow positions are idempotent by candidate or symbol.
- Both books track current price, the CSI 300 benchmark, return, excess return, and maximum drawdown since entry.
- One review is generated at each 1/2/5/10/20/60 common-trading-session window.
- A rejected candidate that materially outperforms becomes a “missed opportunity”; a selected candidate that materially underperforms becomes a “mistake”; others are neutral samples.
- New evidence creates a bounded `proposed` weight version only. It becomes `active` and triggers rescoring only after human activation in the Review & Evolution page.

In non-DEMO mode, research charts, shadow entries, and performance learning fail visibly when live prices are unavailable; they never silently use synthetic prices.

<a id="en-install"></a>

### Installation and startup

Python 3.10, 3.11, 3.12, and 3.13 are supported. The setup scripts reject other versions and rebuild an incompatible existing `.venv`.

#### macOS

```bash
git clone https://github.com/anyuzhe/ai_industry_radar_pyqt.git
cd ai_industry_radar_pyqt
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install -r requirements-live.txt
python run.py
```

You can instead run `scripts/setup_macos_m1.command` and then `scripts/run_macos.command`. An M1 Mac with 16 GB can run the desktop application; the default Codex route does not load model weights locally.

#### Windows 10/11

```bat
git clone https://github.com/anyuzhe/ai_industry_radar_pyqt.git
cd ai_industry_radar_pyqt
py -3.12 -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install -r requirements-live.txt
python run.py
```

You can instead use `scripts\setup_windows.bat` and `scripts\run_windows.bat`. The installer selects an available interpreter from 3.13 down to 3.10.

The first default launch creates or opens `data/industry_radar_live.db` and does not seed synthetic signals. Because AKShare is enabled by default, the complete default workflow needs `requirements-live.txt`. The UI can still open without all live prerequisites, but scans, price retrieval, and research will report explicit errors when dependencies or authentication are missing.

<a id="en-usage"></a>

### Common operations

Scan enabled live sources over the last 48 hours:

```bash
python scripts/run_live_scan.py --since-hours 48
```

Use strict exit codes for cron or Task Scheduler:

```bash
python scripts/run_live_scan.py \
  --since-hours 48 \
  --fail-on-source-error \
  --fail-if-empty \
  --fail-if-no-records
```

Run an isolated, single-candidate “live data + local Codex” acceptance:

```bash
python scripts/run_live_pipeline.py --config config/live_test.yaml
```

The command verifies non-DEMO mode, safety flags, all-Agent routing to local Codex, CLI readiness, live sources and records, exactly 24 Agent states, and `local_codex` as the provider for completed calls. It never sends a broker order.

To import your own signals, open “Signals & Evidence” → “Import CSV / JSON” and choose a `.csv`, `.json`, or `.jsonl` file. Examples are in [`data/demo/`](data/demo/).

An optional DEMO must use both a separate override configuration and a separate database. Do not set only `AIRADAR_DEMO_MODE=true` against the default live database. For example, create an uncommitted local override:

```yaml
app:
  demo_mode: true
  database_path: "data/industry_radar_demo_local.db"
  export_dir: "exports/demo_local"
  log_dir: "logs/demo_local"

pipeline:
  use_llm_in_demo: false
```

Run it with:

```bash
python run.py --config /path/to/demo.local.yaml
```

Explicit DEMO mode uses deterministic Mock responses and synthetic prices by default. It validates workflow mechanics without consuming live model quota and is not evidence of market performance.

<a id="en-acceptance"></a>

### Live acceptance and tests

#### Recorded live acceptance snapshot

The [build and acceptance report](docs/07_构建与验收报告.md) records a completed loop on 2026-08-30 using isolated `config/live_test.yaml`:

- five symbol-addressable company disclosure signals remained after AKShare keyword and false-positive filtering;
- a broad bare “storage” false positive was removed and replaced by a `688515` chip-design event;
- prices came from Tencent-backed live A-share and CSI 300 daily data;
- among 24 Agent states, 11 completed with `local_codex / gpt-5.6-luna` and 13 were skipped by the Intelligence Director cost gate;
- the decision was “watch” and zero broker orders were sent;
- the rescan produced `inserted=0 / merged=5 / skipped_duplicates=5`, demonstrating idempotent merging and duplicate filtering;
- aggregated AKShare evidence remained `official=false`.

This is a historical acceptance of collection, routing, auditability, and safety—not a return claim or a promise that external APIs, market data, or models will produce the same result later. Re-running it requires working network access, the AKShare upstream interface, and a logged-in Codex CLI account with access to the configured model.

#### Automated checks

Install development dependencies and run the suite:

```bash
pip install -e ".[dev]"
python -m pytest -ra
```

Validate configuration:

```bash
python scripts/check_config.py
```

The delivery verifier checks repository structure, 24 Agent definitions, 12 pages, safety flags, likely secret patterns, Python syntax, model routes, and pytest:

```bash
python scripts/verify_delivery.py
```

Headless Qt smoke test:

```bash
QT_QPA_PLATFORM=offscreen python run.py \
  --smoke-test \
  --screenshot exports/smoke.png
```

Tests cover clustering/deduplication, ambush gates, non-DEMO Mock rejection, model fallback, read-only and redacted Codex CLI execution, scheduler locking/idempotence, event study and anti-lookahead, paper/shadow portfolios, performance windows, incremental learning, SQLite, service integration, and static/window UI smoke checks.

<a id="en-structure"></a>

### Repository layout

```text
ai_industry_radar_pyqt/
├── app/
│   ├── agents/          # 24-Agent definitions, prompts, and runner
│   ├── analytics/       # Crowding, ambush gates, technical/fundamental, risk, event study
│   ├── core/            # YAML config, environment, OS keyring, SQLite, logging
│   ├── data/            # AKShare, optional sources, local imports, explicit DEMO
│   ├── domain/          # Pydantic domain models
│   ├── llm/             # Codex CLI, cloud API, and Ollama providers
│   ├── orchestration/   # 24-Agent pipeline, cost admission, automatic scheduling
│   ├── services/        # Signals, reports, portfolios, performance, learning, health, notifications
│   └── ui/              # PyQt6 window, 12 pages, theme, and workers
├── config/              # Defaults, model routes, sources, Agents, and industry chains
├── data/demo/           # Local import examples
├── docs/                # Quick start, manual, design, compliance, and acceptance
├── scripts/             # Setup, startup, scans, acceptance, secrets, and delivery checks
├── tests/               # Unit, integration, runtime-safety, and UI tests
├── requirements.txt
├── requirements-live.txt
├── pyproject.toml
└── run.py
```

Runtime databases, logs, and exports are ignored by default. Research data can be sensitive or license-restricted and should not be committed merely for convenience.

<a id="en-safety"></a>

### Safety, data, and compliance boundaries

The default safety direction is deliberately difficult to bypass:

- `paper_trading_only: true`;
- `broker_execution_enabled: false`;
- `require_human_approval: true`;
- a buy candidate is downgraded without official evidence, at least two independent sources, all three ambush gates, fresh evidence, and a valid risk plan;
- price and quantity require another human confirmation before a paper position is recorded;
- non-DEMO models, research prices, shadow positions, and performance learning may not silently fall back to Mock;
- hidden reasoning is not stored, model output is not treated as a source, and evidence fabrication is prohibited;
- the Feishu adapter only sends a research summary and safety reminder; it is not a broker channel.

Production users remain responsible for:

1. license, terms-of-use, and redistribution review for AKShare, Tencent, and every external data/model service;
2. retrieving exchange or company originals and verifying the actual availability time of disclosures;
3. adjustment conventions, suspensions, price limits, delistings, taxes/fees, survivorship bias, and an authoritative market calendar;
4. prompt-injection, malicious web content, personal data, log security, and backups;
5. legal review for investment advice, recommendations, automated trading, and the user's jurisdiction;
6. if live execution is ever developed, an independent broker gateway, order idempotence, and non-LLM hard risk controls. None of those exist in this project today.

<a id="en-community"></a>

### Documentation, contributing, and license

Recommended documents:

- [Quick start](docs/01_快速开始.md)
- [User manual](docs/02_用户操作手册.md)
- [Safety and compliance](docs/03_安全与合规.md)
- [Data import format](docs/04_数据导入格式.md)
- [Acceptance checklist](docs/05_验收清单.md)
- [Model and interface verification](docs/06_模型与接口核验.md)
- [Build and acceptance report](docs/07_构建与验收报告.md)
- [24-Agent architecture and routing](docs/design/02_24Agent架构与模型路由.md)
- [Data-source and evidence specification](docs/design/03_数据源接入与证据规范.md)
- [Event study and self-learning](docs/design/04_回测与自我学习方法.md)
- [Transcripts and corrections](docs/transcripts/)

Issues and pull requests are welcome. Please:

1. create a focused branch from `main`;
2. never commit API keys, tokens, `.env.local`, runtime databases, unlicensed data, or sensitive model output;
3. add tests and update both README languages for changes to algorithms, routes, safety gates, or the database;
4. run `python scripts/verify_delivery.py` before submitting.

This project is licensed under [GNU GPL v3.0 only](LICENSE). PyQt6 and other dependencies retain their own licenses. Read the [third-party licensing notes](THIRD_PARTY_LICENSES.md) and obtain appropriate legal review before distributing a closed-source binary.

#### Disclaimer

This project is for software engineering, research-process management, event studies, and paper trading only. It is not investment advice, a stock recommendation, a return guarantee, or an offer to trade. Sample and return figures in the source videos are the original creator's statements; repository demonstration data is synthetic. Independently verify evidence, data rights, market rules, and risk before using any live output.

[简体中文](#zh-cn) · [Back to top](#readme-top)
