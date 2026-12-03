# 远安看盘

**智能选股终端** —— 面向 A 股的自托管实时看盘与多策略选股系统。

后端 FastAPI，前端 React 18 + Vite + TypeScript + Tailwind，深色玻璃拟态界面，红涨绿跌。数据源为公开免费接口，无需付费 key。

## 功能

- **实时行情**：沪深京全市场约 5400 支股票，报价、K 线、分时、指数、板块、涨跌停、龙虎榜，数据源带来源标注
- **多策略选股**：9 个内置策略，可切换运行；支持自定义策略接入
- **候选股 / 持仓**：策略下拉 + 一键买入；持仓卡强制 T+1、1 手 = 100 股、涨跌停价格限制（主板 ±10%，创业板/科创板 ±20%）
- **个股详情**：K 线 / 日线 / 分时合并单卡切换，基本面并列展示地域板块与行业分类；休市日默认加载上一交易日分钟线
- **回测**：年化收益、最大回撤、Sharpe、胜率四项指标
- **市场状态**：盘前 / 开盘 / 午休 / 收盘自动识别，休市展示上一交易日收盘分析
- **自选股**：侧边栏独立 watchlist + 搜索，个股详情可一键加入自选

## 内置策略

| 策略 | 逻辑 |
|---|---|
| `overnight` | 尾盘买入次日开盘卖出，6 因子加权打分 |
| `volume_breakout` | 量比 > 2 且突破 20 日高点 + 均线多头 |
| `ma_pullback` | 均线多头下缩量回踩 MA10/MA20 企稳反弹 |
| `lowvol_trend` | 低波动率 + 趋势向上，稳健上行 |
| `macd_cross` | MACD 金叉 + 零轴上方 + 放量确认 |
| `rsi_oversold` | RSI < 30 + 放量止跌，超跌反弹 |
| `bbi_trend` | 价格站上 BBI 且 BBI 向上倾斜 + 放量 |
| `boll_squeeze` | 布林带收缩至近期最低 20% 后向上突破 |
| `breakout_kdj` | 放量突破前高 + KDJ 金叉共振 |

## 快速开始

### 环境

- Python 3.11+（推荐 3.13）
- Node.js 18+（仅前端开发需要；仓库已包含构建好的 `frontend/dist`）

### 后端依赖

```bash
pip install -r backend/requirements.txt
```

### 启动

macOS / Linux：

```bash
python3 start_v2_detached.py
```

服务在 `http://localhost:8800` 后台运行。PID 写入 `/tmp/overnight_v2.pid`，日志写入 `/tmp/overnight_v2.log`。

```bash
tail -f /tmp/overnight_v2.log     # 查看日志
kill $(cat /tmp/overnight_v2.pid) # 停止服务
```

直接前台运行也可用 `python3 -m backend.main`（先 `cd` 到项目根目录）。

### 前端开发

```bash
cd frontend
npm install
npm run dev      # 开发服务器
npm run build    # 构建，输出到 frontend/dist
```

构建产物由后端直接托管，无需单独起前端服务。

## 配置

所有参数集中在 `config.json`：

- `server`：监听地址与端口（默认 `0.0.0.0:8800`）
- `data_source`：行情接口地址、超时、缓存时长
- `universe`：全市场开关与自选股列表
- `screen`：选股过滤条件（涨跌幅、振幅、换手、量比、市值、均线等）
- `weights`：选股因子权重
- `refresh`：报价 / 重选 / 心跳刷新间隔
- `push`：推送方式（日志 / Webhook / 邮件）

修改后重启生效；部分参数可通过 `POST /api/config` 热更新。

## API

服务启动后访问 `http://localhost:8800/docs` 查看完整交互式文档（OpenAPI）。

常用端点：

- `GET /api/snapshot` —— 看板全量数据
- `GET /api/index/{code}` —— 指数行情与 K 线
- `GET /api/stock/{code}` —— 个股详情
- `GET /api/strategies` —— 策略列表
- `POST /api/select` —— 执行选股
- `POST /api/backtest/run` —— 运行回测
- `GET /api/watchlist` / `POST /api/watchlist/add` —— 自选股管理
- `GET /api/holdings` / `POST /api/holdings/buy` / `POST /api/holdings/sell` —— 持仓与交易

## 数据来源

腾讯（`qt.gtimg.cn`、`web.ifzq.gtimg.cn`）、东方财富（`push2.eastmoney.com`）、新浪、通达信、同花顺、巨潮资讯。均为公开免费接口，无需鉴权。

每条报价携带命中的 `source` 字段，界面标注数据出处。新浪接口带熔断处理，失败时自动切换其他数据源。

## 目录结构

```
backend/         FastAPI 后端主程序、数据管道、策略与回测引擎
  main.py         API 路由与服务入口
  services/      回测、选股、数据管道、新闻、行情存储
  scripts/       数据 ETL 与同步脚本
src/             底层业务模块（数据库、抓取、选股、调度、推送、数据源适配）
frontend/        React 18 + Vite + TypeScript 前端
  src/           页面与组件源码
  dist/          已构建的静态产物（由后端托管）
data/            运行时快照（JSON）；数据库文件不纳入版本控制
scripts/         报告生成脚本
```

## 说明

本仓库不包含本地行情数据库（`data/*.duckdb`）：历史 K 线由数据同步接口按需拉取重建，首次运行后本地生成。

## 免责声明

本项目为技术研究与个人学习用途，所有选股信号、回测结果和分析均为基于历史数据的概率性推断，**不构成投资建议**。市场有风险，投资需谨慎。
