# -*- coding: utf-8 -*-
"""
调度模块：后台常驻线程，按交易时段定时刷新报价与选股并触发推送。
交易时段判定（本地时间，周末视为休市）：
  盘前  09:00-09:30   展示前一交易日隔夜池，刷新指数
  早盘  09:30-11:30   实时报价(quote_interval_sec) + 定期重选(rescreen_interval_min)
  午休  11:30-13:00   心跳
  午盘  13:00-15:00   同早盘
  盘后  15:00-15:30   执行隔夜选股(overnight)，落盘并推送 overnight_ready
  其它              心跳(offhours_heartbeat_sec)
"""

import os
import time
import json
import threading
import datetime

try:
    import config as cfg_mod
except Exception:
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import config as cfg_mod

import database as db
from backtest import Backtester

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(HERE, "..", "data")


def _hm(s):
    h, m = s.split(":")
    return int(h) * 60 + int(m)


class Phase:
    PREMARKET = "premarket"
    MORNING = "morning"
    LUNCH = "lunch"
    AFTERNOON = "afternoon"
    POSTMARKET = "postmarket"
    CLOSED = "closed"


def get_phase(trading, now=None):
    now = now or datetime.datetime.now()
    if now.weekday() >= 5:  # 周六日
        return Phase.CLOSED
    mins = now.hour * 60 + now.minute
    t = trading
    if _hm(t["premarket"][0]) <= mins < _hm(t["premarket"][1]):
        return Phase.PREMARKET
    if _hm(t["morning"][0]) <= mins < _hm(t["morning"][1]):
        return Phase.MORNING
    if _hm(t["lunch"][0]) <= mins < _hm(t["lunch"][1]):
        return Phase.LUNCH
    if _hm(t["afternoon"][0]) <= mins < _hm(t["afternoon"][1]):
        return Phase.AFTERNOON
    if _hm(t["postmarket"][0]) <= mins < _hm(t["postmarket"][1]):
        return Phase.POSTMARKET
    return Phase.CLOSED


PHASE_LABEL = {
    Phase.PREMARKET: "盘前",
    Phase.MORNING: "交易中(早)",
    Phase.LUNCH: "午休",
    Phase.AFTERNOON: "交易中(午)",
    Phase.POSTMARKET: "盘后",
    Phase.CLOSED: "休市",
}


class Scheduler:
    def __init__(self, cfg, fetcher, screener, notifier, state):
        self.cfg = cfg
        self.fetcher = fetcher
        self.screener = screener
        self.notifier = notifier
        self.state = state            # 共享状态字典（含 lock）
        self.refresh = cfg["refresh"]
        self.trading = cfg["trading"]
        self.running = False
        self.thread = None
        self._last_screen = 0
        self._overnight_done_date = ""

    def start(self):
        self.running = True
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()
        self.notifier.log("调度器已启动")
        # 初始选股放到独立守护线程，避免阻塞主线程导致 HTTP 服务延迟绑定端口
        # （网络拉取慢/卡时，服务仍能在秒级起立并响应健康检查）
        threading.Thread(target=self._initial_screen, daemon=True).start()

    def _initial_screen(self):
        """启动即跑一次选股，保证看板非空（休市时展示上一交易日收盘选股分析）。"""
        try:
            codes = self.fetcher.get_stock_list()
            phase = get_phase(self.trading)
            tag = "上一交易日收盘" if phase in (Phase.CLOSED, Phase.PREMARKET, Phase.LUNCH) else "初始化选股"
            self._run_screen(codes, tag=tag)
        except Exception as e:
            self.notifier.log("初始化选股失败: %s" % e, "WARN")
            self._load_last_snapshot()

    def _load_last_snapshot(self):
        """从上次落盘快照恢复候选池（用于网络异常或快速启动时）。"""
        fp = os.path.join(DATA_DIR, "last_snapshot.json")
        if not os.path.exists(fp):
            return
        try:
            with open(fp, "r", encoding="utf-8") as f:
                data = json.load(f)
            st = self.state
            with st["lock"]:
                st["candidates"] = data.get("candidates", [])
                st["last_screen_time"] = data.get("time", "")
                st["last_screen_tag"] = data.get("tag", "上次缓存")
            self.notifier.log("已加载上次选股快照 %d 只" % len(data.get("candidates", [])), "INFO")
        except Exception as e:
            self.notifier.log("加载快照失败: %s" % e, "WARN")

    def stop(self):
        self.running = False

    def _loop(self):
        while self.running:
            try:
                self._tick()
            except Exception as e:
                self.notifier.log("调度异常: %s" % e, "ERROR")
            # 短暂休眠，按阶段选择间隔
            phase = get_phase(self.trading)
            if phase in (Phase.MORNING, Phase.AFTERNOON):
                sleep = self.refresh.get("quote_interval_sec", 5)
            elif phase == Phase.PREMARKET:
                sleep = self.refresh.get("premarket_refresh_sec", 30)
            else:
                sleep = self.refresh.get("offhours_heartbeat_sec", 60)
            time.sleep(sleep)

    def _tick(self):
        phase = get_phase(self.trading)
        st = self.state
        with st["lock"]:
            st["phase"] = phase
            st["phase_label"] = PHASE_LABEL.get(phase, "未知")
            st["server_time"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # 指数始终刷新（轻量）
        try:
            idx = self.fetcher.get_indices()
            with st["lock"]:
                st["indices"] = idx
        except Exception as e:
            self.notifier.log("指数刷新失败: %s" % e, "WARN")

        # 市场情绪 & 板块（交易时段刷新，非交易时段跳过）
        if phase in (Phase.MORNING, Phase.AFTERNOON, Phase.POSTMARKET):
            try:
                sentiment = self.fetcher.get_market_sentiment()
                with st["lock"]:
                    st["sentiment"] = sentiment
            except Exception:
                pass
            try:
                sectors = self.fetcher.get_sectors()
                with st["lock"]:
                    st["sectors"] = sectors
            except Exception:
                pass

        # 盘前自动执行回测（追踪昨日隔夜池次日表现）
        if phase == Phase.PREMARKET:
            self._check_backtest()

        if phase in (Phase.MORNING, Phase.AFTERNOON):
            self._trading_tick(phase)
        elif phase == Phase.POSTMARKET:
            self._postmarket_tick()
        else:
            pass

    def _trading_tick(self, phase):
        st = self.state
        codes = self.fetcher.get_stock_list()
        # 实时报价（候选 + 全池用于重选）
        try:
            rt = self.fetcher.get_realtime(codes)
            with st["lock"]:
                st["realtime"] = rt
        except Exception as e:
            self.notifier.log("实时报价刷新失败: %s" % e, "WARN")

        now = time.time()
        rescreen_min = self.refresh.get("rescreen_interval_min", 3)
        if now - self._last_screen >= rescreen_min * 60:
            self._last_screen = now
            self._run_screen(codes, tag="盘中重选")
            self._check_big_change()

    def _run_screen(self, codes, tag="选股"):
        st = self.state
        try:
            results = self.screener.screen(codes)
            t = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            today = datetime.date.today().isoformat()
            with st["lock"]:
                st["candidates"] = results
                st["last_screen_time"] = t
                st["last_screen_tag"] = tag
            # 落盘最新快照
            try:
                os.makedirs(DATA_DIR, exist_ok=True)
                with open(os.path.join(DATA_DIR, "last_snapshot.json"), "w", encoding="utf-8") as f:
                    json.dump({"time": t, "tag": tag, "candidates": results}, f, ensure_ascii=False, indent=2)
            except Exception:
                pass
            # 存入 SQLite
            try:
                db.save_picks(today, t, tag, results)
            except Exception as e:
                self.notifier.log("选股结果入库失败: %s" % e, "WARN")
            self.notifier.log("%s完成，候选 %d 只" % (tag, len(results)), "INFO")
        except Exception as e:
            self.notifier.log("选股失败: %s" % e, "ERROR")

    def _postmarket_tick(self):
        st = self.state
        today = datetime.date.today().isoformat()
        if self._overnight_done_date == today:
            return
        codes = self.fetcher.get_stock_list()
        self._run_screen(codes, tag="隔夜选股")
        with st["lock"]:
            picks = st.get("candidates", [])
            st["overnight_picks"] = picks
            st["overnight_date"] = today
        self._overnight_done_date = today
        # 存入 SQLite
        try:
            db.save_overnight_pool(today, picks)
        except Exception as e:
            self.notifier.log("隔夜池入库失败: %s" % e, "WARN")
        # 落盘
        try:
            os.makedirs(DATA_DIR, exist_ok=True)
            with open(os.path.join(DATA_DIR, "overnight_%s.json" % today), "w", encoding="utf-8") as f:
                json.dump({"date": today, "picks": picks}, f, ensure_ascii=False, indent=2)
        except Exception as e:
            self.notifier.log("隔夜结果落盘失败: %s" % e, "WARN")
        # 推送
        self.notifier.notify("overnight_ready", {
            "time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "picks": picks,
        })

    def _check_big_change(self):
        st = self.state
        thr = self.cfg.get("push", {}).get("big_change_pct", 3.0)
        with st["lock"]:
            cands = st.get("candidates", [])
        for c in cands:
            if abs(c.get("pct", 0)) >= thr:
                self.notifier.notify("big_change", {
                    "stock": c, "threshold": thr,
                })
                break  # 每轮至多提醒一次，避免刷屏

    def force_screen(self):
        codes = self.fetcher.get_stock_list()
        self._run_screen(codes, tag="手动触发")

    def _check_backtest(self):
        """盘前检查是否需要执行回测（每天最多一次）。"""
        today = datetime.date.today().isoformat()
        key = "_backtest_done_%s" % today
        if getattr(self, key, False):
            return
        try:
            bt = Backtester(self.fetcher, self.notifier)
            count = bt.run_backtest()
            if count > 0:
                setattr(self, key, True)
        except Exception as e:
            self.notifier.log("回测执行失败: %s" % e, "WARN")
