# investment-ledger-report

基于证券交易流水CSV、投资账本（TZZB）与Tushare行情数据的全景深度证券投资分析Skill，支持**原版实数模式**与**深度脱敏标准化中性研究版**双模式输出，内置十三维量化归因、25至27张高清复盘图表、双路子代理视觉QA与三支柱MTM守恒门禁。

## 核心特性

1. **全周期与多时间切片**：统一支持全周期历史复盘、近三年独立切片及单年度全景深度总结，自动处理跨期结转市值、送转股除权与打新中签本金。
2. **双模式可控输出**：
   1）**原版实数模式（`--mode raw`）**：展示真实金额（自动适配万元/亿元/元）、股数、交易日期与证券代码名称，自动掩码完整资金账号并阻断本机绝对路径泄露。
   2）**深度脱敏标准化研究版（`--mode deep`）**：自动映射全部标的为`标的W01..Wn` / `标的L01..Ln`（仅保留上市板块与大类行业标签），全量将金额/规模/费用转为占总盈利%、占总成交%、收益率%或基点bp，个股复盘采用`首买收盘=100.00`归一化指数与`T+0`相对交易日横轴，并彻底清除任何“脱敏、匿名、防反推”等元字样。
3. **三支柱MTM守恒门禁**：强制核对`权益标的MTM盈亏 + 税后净股息 + 国债逆回购净息`与账户账面累计收益（默认容忍误差`<=0.5%`），未通过守恒校验直接阻断下游流程。
4. **配套纯标准库CLI校验工具**：`scripts/redaction_mapper.py` 与 `scripts/ledger_audit.py` 仅依赖Python3标准库，直接经`uv run python3`运行，覆盖CSV清洗、三支柱对账、排版检验与防泄露正则审计。

## 目录结构

```text
investment-ledger-report/
├── SKILL.md                                 # 主控流程与触发规范
├── README.md                                # 项目说明与安装指引
├── LICENSE                                  # MIT开源协议
├── .gitignore                               # Git忽略配置
├── references/
│   ├── analytics-and-charts-spec.md         # 十三章结构、量化指标口径与图表矩阵规范
│   ├── deep-redaction-spec.md               # 深度脱敏标准化中性研究版四重铁律
│   └── report-style-and-qa.md               # 简体中文排版红线、润色要点与双路视觉QA模板
└── scripts/
    ├── redaction_mapper.py                  # W/L标的映射与衍生黑名单生成CLI
    └── ledger_audit.py                      # CSV核验、三支柱对账与报告防泄露审计CLI
```

## 安装方式

兼容Antigravity、Codex、Claude Code等支持Agent Skills标准的工具，将仓库克隆至全局技能目录即可生效：

```bash
git clone git@github.com:xiongking/investment-ledger-report.git ~/.agents/skills/investment-ledger-report
```

## CLI工具快速用法

1. **CSV流水核验**：
```bash
uv run python3 ~/.agents/skills/investment-ledger-report/scripts/ledger_audit.py audit-csv \
  --csv 交易记录.csv \
  --start-date 2025-01-01 \
  --output 工作底稿/csv核验报告.json
```

2. **三支柱MTM守恒对账**：
```bash
uv run python3 ~/.agents/skills/investment-ledger-report/scripts/ledger_audit.py reconcile \
  --stocks-pnl 120000.00 --net-div 4500.00 --repo-net 3500.00 \
  --tzzb-profit 128000.00 --max-diff-pct 0.5 \
  --output 工作底稿/三支柱对账结果.json
```

3. **生成深度脱敏映射与黑名单**：
```bash
uv run python3 ~/.agents/skills/investment-ledger-report/scripts/redaction_mapper.py build \
  --workpaper 工作底稿/量化与多维归因底稿.json \
  --output 工作底稿/映射与黑名单配置.json
```

4. **成文终检与防泄露审计**：
```bash
uv run python3 ~/.agents/skills/investment-ledger-report/scripts/ledger_audit.py audit-report \
  --mode deep \
  --report 全景深度证券投资分析报告_标准化研究版.md \
  --chart-dir 图表_标准化 --expected-charts 27 \
  --blacklist-json 工作底稿/映射与黑名单配置.json \
  --output 工作底稿/终检报告.json
```

## 免责声明

本Skill及所生成报告仅用于个人交易记录复盘、风险分析与证券投资研究方法论展示，不构成任何证券买卖指令、收益承诺或持牌投资顾问正式意见。
