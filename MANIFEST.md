# 交付清单

项目：AI 产业雷达投研系统（PyQt6 / Python）<br>
版本：1.0.0<br>
交付日期：2026-08-30

## 核心成果

- 两份原始语音转写与两份精校逐字稿；
- 一份高置信度错词表和低置信度校注；
- 12 页面 PyQt6 桌面应用；
- 24 个可运行 Agent、分组并行编排、预算闸门与模型回退；
- 当前 `active_route_profile: local_codex` 将所有非 DEMO 岗位统一路由到
  本地 Codex CLI `gpt-5.6-luna`；`cloud_api` 保留 DeepSeek/Kimi/Codex 云端分工与回退策略，供后续显式切换；
- 保留的云 API 档案所需模型 Key 由系统钥匙串服务
  `ai-industry-radar` 保存，配套
  `scripts/manage_secrets.py` 管理入口；
- Gemini/千问/OpenAI 原生联网搜索载荷；
- 已启用 AKShare AI 产业关键词过滤的上市公司披露信号，以及
  Tencent 行情后端的真实 A 股/沪深 300 价格；RSS 及其他数据适配保留，但 RSS 默认关闭；
- 主题/标的/时间/标题约束的事件聚类，以及规范化 URL 和来源标题日期双重证据去重；
- 拥挤度报警、来源独立性、主题年龄、产业埋伏池三道闸门；
- 产业链、财务拐点、技术指标、风险收益比和仓位预算；
- 事件研究、交易费用、防未来函数、模拟组合与自动影子组合；
- 组合/影子绩效快照、相对基准、最大回撤和 1/2/5/10/20/60 日复盘窗口；
- 增量学习权重版本、人工审批激活、确认日历、每日自审与费用台账；
- 盘前/盘中/盘后三时段自动调度、持久化幂等认领、有限宽限补跑与结构化错误；
- 默认 `demo_mode=false`，主库独立为 `data/industry_radar_live.db`；非 DEMO
  行情、模型、影子组合和绩效学习禁止静默使用 Mock；
- `fast` / `balanced` / `thorough` 三档模型运行速度；当前 `fast`
  使用 Codex Luna low reasoning，显式切到云档案时才对 DeepSeek/Kimi
  关闭 thinking 并设置 Kimi 温度 0.6；
- Markdown/JSON 报告导出和合成样例；
- Python 3.10–3.13、macOS M1 与 Windows 安装/启动脚本，安装时包含 live 依赖；
- 交付自检脚本及自动化测试。

## 关键入口

| 目的 | 文件 |
|---|---|
| 项目总说明 | `README.md` |
| 启动桌面端 | `python run.py` |
| macOS M1 安装 | `scripts/setup_macos_m1.command` |
| Windows 安装 | `scripts/setup_windows.bat` |
| 扫描真实数据源 | `scripts/run_live_scan.py` |
| 真实数据 + 本地 Codex 验收 | `python scripts/run_live_pipeline.py`（`config/live_test.yaml`；隔离库 `data/industry_radar_live_acceptance_final.db`） |
| 三时段自动扫描 | 启动桌面端；`pipeline.auto_schedule_enabled=true` |
| 交付自检 | `scripts/verify_delivery.py` |
| 模型密钥管理 | `python scripts/manage_secrets.py --help` |
| 非敏感连接模板 | `.env.example`；生成的 `.env.local` 仅放 Base URL / `CODEX_CLI_PATH`，权限 `0600` |
| 模型路由 | `config/models.yaml` |
| 24 Agent 定义 | `config/agents.yaml` |
| 数据源配置 | `config/data_sources.yaml` |
| 精校逐字稿 | `docs/transcripts/` |
| 系统设计 | `docs/design/` |
| 演示报告 | `docs/examples/` |
| 验收报告 | `docs/07_构建与验收报告.md` |

## 交付状态

- 自动化测试与交付自检：已通过；
- Qt 离屏窗口冒烟测试：已通过；仅可能因测试机字体不全出现中文 glyph 警告；
- 无密钥 24 Agent 流水线：已独立运行并验证 24 条 Agent 记录及 Markdown/JSON 导出；
- 当前路由档案为 `local_codex`：`cheap/kimi/audit/research/vision/contrarian/decision/local`
  全部解析为 `local_codex/gpt-5.6-luna`，不配置 Mock 回退；
- Codex CLI 调用采用 `codex exec`、只读沙箱、ephemeral 会话，并忽略用户配置与规则；
- 最终有效验收库为 `data/industry_radar_live_acceptance_final.db`；
  AKShare 保留 5 条有效信号，宽泛裸“存储”误命中已过滤，由
  `688515` 芯片设计事件补位；24 条 Agent 审计记录中 11 条由
  `local_codex/gpt-5.6-luna` 完成，13 条因情报总监成本闸门跳过；
  结论为“观望”，券商订单数为 0；复扫已实测通过，结果为
  `inserted=0` / `merged=5` / `skipped_duplicates=5`；
- AKShare 公告为聚合链接，对应证据保持 `official=false`，不冒充交易所或公司官方原文；
- 自动调度：应用运行期间按三时段执行，执行状态与结果持久化；应用关闭时不补充后台常驻进程；
- 自学习：只自动生成 `proposed` 权重版本，必须人工审批后才能激活；
- 实盘券商执行：未实现、默认禁用；
- 源码与交付文件不包含真实密钥；本机凭据仅存入系统钥匙串。付费数据和博主私有 5.4 万样本不包含。

`SHA256SUMS.txt` 提供交付目录内各文件的 SHA-256 校验值。
