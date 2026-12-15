---
name: investment-ledger-report
description: 基于投资账本流水CSV或TZZB与Tushare MCP数据，生成全周期、近三年或单年度全景深度证券投资分析报告与25至27张高清复盘图表，并支持原版实数与标准化中性深度脱敏双模式输出。当用户要求复盘交易流水、开展多角度持仓与收益归因、绘制十大盈亏股买卖点及后期走势图、或出具深度脱敏/标准化对外研究报告时触发。
---

# 投资账本全景深度证券投资分析

## Overview

本技能将“投资账本交易流水与账户净值”转化为可复核、图表化、达到机构外发可读性的十三章全景证券投资深度分析报告，同时支持**原版实数模式**与**深度脱敏模式（标准化中性研究版）**。核心机制是先以“个股MTM盈亏+税后净股息+逆回购净息”建立>=99.5%守恒门槛，再产出量化底稿、高清复盘图表、双路只读子代理视觉QA与自动化文本/防泄露审计。

## Dependencies

- **数据接入与行情补齐**：优先调用 `TZZB` MCP 获取日频资产净值与账户持仓；调用 `migrated-settings_tushare` MCP 补齐十大盈亏股前复权日线与MA20/MA60（遇无权限或断连则立即说明并回退至本地CSV/缓存底稿，严禁编造数据）。
- **表达润色与排版外发**：报告定稿前必须按 `humanizer-zh` 的三十一条规则完成语言审校；若用户需要A4机构PDF或可编辑Word，直接衔接 `institutional-research-pdf` 与 `institutional-research-word` 技能导出，不在本技能内重复造轮子。

## 输出模式选择（二选一）

1. **原版实数模式（`--mode raw`）**：保留真实金额（按体量自动选用万元/亿元/元）、真实股数、真实日期与证券代码名称；仅将完整资金账号统一掩码为`尾号XXXX`且不暴露本机绝对路径。
2. **深度脱敏模式（`--mode deep`，标准化中性研究版）**：一步到位用于对外分享或方法论研究。所有标的映射为 `标的W01..Wn` / `标的L01..Ln` 并仅标注“上市板块·大类行业”，金额/规模/费用全量转为占总盈利%、占总成交%、收益率%或基点bp，个股价格归一化为`首买收盘=100.00`且时间轴转为`T+0`相对交易日，同时**正文、标题、图例与目录名彻底禁止出现“脱敏、匿名、隐去、防反推、反反推、隐私、L3、彻底移除”等元字样**。详细规则按需读取 [deep-redaction-spec.md](references/deep-redaction-spec.md)。

## 六阶段标准化工作流

所有研究工作底稿（JSON、映射表、脚本）必须统一存放于当前工作区根目录的 `工作底稿/` 目录下，禁止存放于会话临时目录。

### 阶段一：多源接入与周期切片

1. 确定时间窗口（全周期 / 近三年 / 单年度）与输出模式（原版 / 深度脱敏）。
2. 从 `TZZB` MCP 或本地导出CSV装载全量流水与日频净值，调用 `scripts/ledger_audit.py audit-csv` 核验字段完整性、重复行与账户分布。
3. 若切片为跨年/独立子窗口（如近三年或单年度），必须显式核定**期初结转持仓市值**与**期末未平仓持仓市值**（或确认期初全现金零残留）。
- **完成门禁**：CSV行数、交易日数、账户清单与期初期末基线已写入 `工作底稿/`，无未说明字段缺失。

### 阶段二：十三维量化建模与三支柱MTM守恒门禁

按 [analytics-and-charts-spec.md](references/analytics-and-charts-spec.md) 编写分析脚本并落盘量化底稿JSON，覆盖绩效基准、资金流XIRR、季度/月度切片、尾部VaR/CVaR与回撤、滚动超额与三因子OLS风格Beta、当日收盘vs事前t-1仓位剪刀差、TM/HM择时回归、星期效应、板块行业含息归因、四大战术流派与顺逆境情绪传导、MA60趋势风向与Brinson分解、逆回购净息及五情景压力测试。
调用 `scripts/ledger_audit.py reconcile` 执行三支柱MTM对账：
- **完成门禁**：`权益MTM盈亏 + 税后净股息 + 国债逆回购净息` 与账面累计收益匹配度必须达到 `>=99.5%`（`reconcile` 返回退出码 0），否则立即停步排查送转股、跨期结转市值或打新本金口径，未过门禁严禁进入绘图与写作阶段。

### 阶段三：十大盈亏股复权行情补齐与买卖点台账

1. 确定当前切片下含息或纯交易盈亏Top5盈利股与Top5亏损股。
2. 对尚无本地行情缓存的标的，通过 `migrated-settings_tushare` MCP 获取建仓前60个交易日至期末的 `daily` 与 `adj_factor`（前复权锚定分析期末最后交易日），计算MA20/MA60并自动处理送转除权、次新股上市起点与跨年结转股数。
- **完成门禁**：10只复盘标的行情底稿与买卖点底稿全部生成，`daily_qty_series` 与期末真实持仓严格相等（已清仓标的一律归零）。

### 阶段四：生成 25 至 27 张高清中文图表

1. 统一使用 `uv run --with matplotlib --with numpy python3 ...` 执行绘图，DPI>=200，采用 `PingFang SC / Heiti SC / Arial Unicode MS` 中文字体栈与双Y轴零点对齐，具体规格见 [analytics-and-charts-spec.md](references/analytics-and-charts-spec.md)。
2. 若为深度脱敏模式，先运行 `scripts/redaction_mapper.py build` 生成映射与黑名单JSON，再将全部图表写入中性目录（如 `图表_标准化/`），确保图内标题、图例与标注完全遵循W/L代号、相对坐标与全比率规范。
- **完成门禁**：目标图表目录（`图表_<切片>/` 或 `图表_标准化/`）包含完整25至27张PNG，且每张体积均 `>=100KB`。

### 阶段五：双路并行子代理视觉QA

为避免在主会话加载大量PNG导致上下文退化与延迟飙升，**主会话严禁直接 `read_file` 图片**。必须并行启动2个只读 `research` 子代理：
1. 子代理A负责第 `01` 至第 `14`/`16` 张核心分析图表；
2. 子代理B负责第 `15`/`17` 至第 `25`/`27` 张个股买卖点复盘与汇总图表。
检查标准与标准提示词见 [report-style-and-qa.md](references/report-style-and-qa.md)。发现中文乱码、标签遮挡、边框裁切、双轴错位或泄露风险时，定向修改脚本重绘并复检，直至双子代理均明确输出 `ALL_PASS`。

### 阶段六：十三章报告装配、润色与自动化铁壁校验

1. 依据底稿动态渲染十三章富Markdown报告（排版规范见 [report-style-and-qa.md](references/report-style-and-qa.md)），并应用 `humanizer-zh` 完成全篇自然中文润色。
2. 若为深度脱敏模式，必须确保无任何“脱敏/匿名/防反推”等元字样、无标的简称与代码、无具体金额/单价/股数及精确到日日期。
3. 运行 `scripts/ledger_audit.py audit-report` 执行自动化门禁校验，同时校验既有历史报告文件字节数零改动。
- **完成门禁**：`audit-report` 返回退出码 0（所有错误计数为0），并由主会话对生成报告抽检关键章节片段后向用户交付。

## Utility Scripts（`scripts/` 目录）

所有脚本仅依赖 Python 3 标准库，通过 `uv run python3` 调用，默认将JSON结果写入 `--output` 指定文件：

1. **生成深度脱敏映射与黑名单**：
```bash
uv run python3 ~/.agents/skills/investment-ledger-report/scripts/redaction_mapper.py build \
  --workpaper 工作底稿/量化与多维归因底稿.json \
  --output 工作底稿/映射与黑名单配置.json
```
2. **CSV流水结构核验**（支持 `--start-date` 与 `--end-date` 时间切片）：
```bash
uv run python3 ~/.agents/skills/investment-ledger-report/scripts/ledger_audit.py audit-csv \
  --csv 交易记录.csv \
  --start-date 2025-01-01 \
  --output 工作底稿/csv核验报告.json
```
3. **三支柱MTM守恒对账门禁**：
```bash
uv run python3 ~/.agents/skills/investment-ledger-report/scripts/ledger_audit.py reconcile \
  --stocks-pnl 120000.00 --net-div 4500.00 --repo-net 3500.00 \
  --tzzb-profit 128000.00 --max-diff-pct 0.5 \
  --output 工作底稿/三支柱对账结果.json
```
4. **成文终检与防泄露铁壁审计**（支持 `--mode raw` 与 `--mode deep`）：
```bash
uv run python3 ~/.agents/skills/investment-ledger-report/scripts/ledger_audit.py audit-report \
  --mode deep \
  --report 全景深度证券投资分析报告_标准化研究版.md \
  --chart-dir 图表_标准化 --expected-charts 27 \
  --blacklist-json 工作底稿/映射与黑名单配置.json \
  --output 工作底稿/终检报告.json
```

## 参考文档按需加载指引

- 计算十三维指标口径、设计十三章内容结构及25—27张高清图表时，读取 [analytics-and-charts-spec.md](references/analytics-and-charts-spec.md)。
- 启用深度脱敏（标准化中性研究版）规划映射、归一化图轴与排查泄露词时，读取 [deep-redaction-spec.md](references/deep-redaction-spec.md)。
- 编排Markdown富格式、执行双路子代理视觉QA与 `humanizer-zh` 润色时，读取 [report-style-and-qa.md](references/report-style-and-qa.md)。

## Common Mistakes

1. **未做三支柱MTM对齐便直接出图写作**：跨期结转持仓（未计期初市值）、分红送转股（未加送股数量）、打新中签零二级买入（未扣发行价本金）最易引发上百万元虚增/虚减偏差；务必先过 `reconcile` 门禁再进入下游。
2. **主会话直接读取20余张PNG**：会导致上下文迅速膨胀与首字延迟剧增，必须严格交由并行只读子代理完成视觉QA并仅回传纯文本报告。
3. **深度脱敏版遗留“自证清白”元字样或衍生黑名单简称**：例如正文出现“已对金额进行脱敏处理”“匿名编号W01”或某公司2字简称等字样；必须使用 `redaction_mapper.py` 自动派生简称黑名单并由 `audit-report --mode deep` 强制阻断。
