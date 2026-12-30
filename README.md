# A股 ETF 趋势筛选器

手机上用的 A 股 ETF 趋势筛选网页：从约 100 只覆盖宽基、金融、消费、医药、科技、新能源、军工、周期、红利、跨境等方向的 ETF 中（同一跟踪指数只保留一只），筛出处于上涨趋势的 ETF。

## 筛选规则

- **上涨趋势**：最新收盘价 > EMA20，且 EMA20 > 5 个交易日前的 EMA20。EMA20 用标准递推（k = 2/21）以约一年日线预热计算。
- **规模下限**：默认 ≥ 20 亿元，页面上可改。
- **成交额下限**：近 20 日日均成交额默认 ≥ 1 亿元，页面上可改。
- **未知数据**：缺数据的字段标“未知”，默认不直接判不合格但醒目标注；开启页面上的“严格模式”后，未知也排除。
- 页面还支持只看上涨趋势/看全部、按成交额或规模排序、按分类筛选、按名称/代码/指数搜索。

## 数据来源

- 全部来自 **Yahoo Finance**（非国内数据接口）：日线用 `query1.finance.yahoo.com/v8/finance/chart/<symbol>`，规模尝试用 `quoteSummary` 的 `totalAssets`。
- ETF 清单在 `etfs.json`，每只的代码都用 Yahoo chart 接口验证能取到行情，并用接口返回的英文长名（longName）与中文名、跟踪指数交叉核对；核对不上或重复指数的已剔除。
- **成交额为估算**：近 20 日「成交量 × 收盘价」的均值，不是交易所公布的真实成交额。
- **规模未知说明**：Yahoo 对多数 A 股 ETF 不返回 `totalAssets`，这类 ETF 规模记为未知（`null`），页面上标“未知”；这不代表基金规模小，只是数据源没有该字段。

## 部署方式

- GitHub Actions（`.github/workflows/update.yml`）在每个工作日北京时间 17:30（UTC 09:30，周一至周五）自动运行 `scripts/fetch_data.py` 生成 `data.json`，再用 GitHub Pages 发布整个站点；也支持在 Actions 页面手动触发（workflow_dispatch）。
- 节假日没有新数据时，脚本使用最近交易日数据，仍能成功产出并发布。
- 仓库 Settings → Pages 中 Source 需选择 **GitHub Actions**。
- 本地运行：`python3 scripts/fetch_data.py`（只用 Python 标准库），生成 `data.json` 后用任意静态服务器打开 `index.html` 即可。

## 免责声明

本项目仅供学习和信息参考，数据可能延迟或有误，筛选结果不构成任何投资建议。投资有风险，决策请自行判断。
