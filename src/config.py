# -*- coding: utf-8 -*-
"""
隔夜持股法 · 实时选股与行情看板
配置中心：默认参数在此定义，首次启动时写入 config.json，之后以 config.json 为准（可直接编辑）。
所有字段含义见 README.md / PARAMS.md。
"""

import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(HERE, "..", "config.json")

# ---------------------------------------------------------------------------
# 默认配置（也是参数说明的权威来源）
# ---------------------------------------------------------------------------
DEFAULTS = {
    # 数据源（均为公开接口，无需鉴权；沙箱可能屏蔽 K 线域名，生产环境正常）
    "data_source": {
        "realtime_api": "https://qt.gtimg.cn/q=",
        "kline_api": "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=",
        "intraday_api": "https://web.ifzq.gtimg.cn/appstock/app/kline/mkline?param=",
        "stocklist_api": "https://push2.eastmoney.com/api/qt/clist/get",
        "request_timeout": 12,
        "cache_seconds": 3,        # 实时报价缓存秒数
        "kline_cache_days": 1,     # 日K缓存天数
    },

    # 股票池范围
    "universe": {
        "use_full_market": True,   # True=尝试拉全A代码并筛选；False=仅用 watchlist
        "watchlist": [             # 全市场不可用时回退的精选标的（覆盖多行业/多活跃度）
            "sh600519","sz000858","sz000568","sz002304","sh600809","sz000596",
            "sh600887","sh603288","sz000895","sz300750","sz002594","sh601012",
            "sh600438","sz300274","sz300014","sz002466","sz002460","sz002459",
            "sh603806","sz300763","sh601127","sh600104","sz000625","sh601633",
            "sh600741","sz300433","sz002475","sz002241","sh603501","sh603986",
            "sz300782","sz002049","sz300661","sz000063","sh600050","sh600522",
            "sh600487","sh600498","sh600588","sz002410","sh600570","sz002230",
            "sh600845","sh600760","sh600893","sz002179","sh600150","sz300760",
            "sh603259","sz300122","sz000661","sh600436","sh600276","sz300347",
            "sz300759","sz300142","sh600690","sz000333","sz000651","sh600690",
            "sz002032","sh603486","sz300015","sh600036","sh601318","sh601166",
            "sh601398","sh601939","sh601988","sh600030","sh601688","sz300059",
            "sh601211","sh600999","sz000001","sh600585","sh600031","sz000157",
            "sh600406","sh600900","sh600025","sh601985","sz000002","sh600048",
            "sh601668","sh601390","sh601800","sh600028","sh601857","sh601600",
            "sh600362","sh603993","sh600547","sh600309","sh600426","sh600346",
            "sh601088","sz300144","sz300413","sz002027","sz000876","sz300498",
            "sz002311","sh600009","sh601888","sz300033","sz002415","sz000725",
            "sh600660","sh603605","sz002714","sh600196","sz300750",
        ],
        "include_cyb": True,        # 创业板 300
        "include_kcb": False,       # 科创板 688
        "include_bj": False,        # 北交所 8/4
        "exclude_st": True,         # 排除 ST / *ST / 退
        "exclude_new_days": 10,     # 上市不足 N 日排除（0=不限制）
    },

    # 选股参数（隔夜持股法硬过滤）
    "screen": {
        "min_pct": 0.5,             # 当日涨跌幅下限(%)
        "max_pct": 7.0,             # 当日涨跌幅上限(%)，避开涨停买不进/高风险
        "min_amplitude": 2.0,       # 振幅下限(%)
        "max_amplitude": 9.0,       # 振幅上限(%)
        "min_turnover": 1.5,        # 换手率下限(%)
        "max_turnover": 18.0,       # 换手率上限(%)
        "min_volume_ratio": 1.0,    # 量比下限（放量）
        "min_float_mv": 30.0,       # 流通市值下限(亿)
        "max_float_mv": 1200.0,     # 流通市值上限(亿)
        "ma_bull": [5, 10, 20],     # 价格需同时站上这些均线才算均线多头
        "late_window_minutes": 60,  # 尾盘统计窗口(分钟)
        "late_min_rise_bp": 10,     # 尾盘至少上涨 10 个基点(0.10%)
        "late_slope_positive": True,
        "market_min_pct": -1.5,     # 大盘(上证/创业)涨跌幅下限，低于则整体减分
        "top_n": 20,                # 候选池输出数量
        "min_score": 50,            # 综合评分下限，低于不入选
    },

    # 评分权重（各项得分 0~1，加权求和后即为 0~100 综合评分；总和应为 100）
    "weights": {
        "late_strength": 30,        # 尾盘走强（隔夜策略最核心）
        "pct_fit": 15,              # 当日涨幅适配度
        "amplitude_fit": 12,        # 振幅适配度
        "volume_expand": 15,        # 放量程度
        "ma_bull": 18,              # 均线多头排列
        "turnover_fit": 10,         # 换手率适配度
    },

    # 刷新频率（秒/分钟）
    "refresh": {
        "quote_interval_sec": 5,        # 交易时段实时报价刷新间隔
        "rescreen_interval_min": 3,     # 交易时段重新选股间隔
        "offhours_heartbeat_sec": 60,   # 非交易时段心跳间隔
        "premarket_refresh_sec": 30,    # 盘前刷新间隔
    },

    # 交易时段（本地时间，24h 制 "HH:MM"）
    "trading": {
        "premarket":  ["09:00", "09:30"],
        "morning":    ["09:30", "11:30"],
        "lunch":      ["11:30", "13:00"],
        "afternoon":  ["13:00", "15:00"],
        "postmarket": ["15:00", "15:30"],
    },

    # 推送
    "push": {
        "enabled": True,
        "method": "log",            # log | webhook | email
        "webhook_url": "",          # 企业微信/飞书 群机器人 webhook
        "email": {"smtp_host": "", "smtp_port": 465, "user": "", "password": "", "to": ""},
        "notify_on": ["overnight_ready", "big_change"],
        "big_change_pct": 3.0,      # 候选/持仓单日波动超此值提醒
    },

    # 服务
    "server": {"host": "0.0.0.0", "port": 8800},
}


def load_config():
    """加载配置：存在 config.json 则读取并合并默认值，否则写入默认。"""
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                user = json.load(f)
            cfg = _deep_merge(DEFAULTS, user)
            return cfg
        except Exception:
            pass
    # 首次：落盘默认配置
    save_config(DEFAULTS)
    return DEFAULTS


def save_config(cfg):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def _deep_merge(base, override):
    out = dict(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def get_path(cfg, path, default=None):
    cur = cfg
    for p in path.split("."):
        if isinstance(cur, dict) and p in cur:
            cur = cur[p]
        else:
            return default
    return cur
