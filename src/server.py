# -*- coding: utf-8 -*-
"""
HTTP 服务 + API：无第三方依赖（仅标准库）。
提供看板页面与实时数据接口，内嵌调度器后台线程。
"""

import os
import sys
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
WEB_DIR = os.path.join(ROOT, "web")
sys.path.insert(0, HERE)

import config as cfg_mod
from fetcher import Fetcher
from screener import Screener
from push import Notifier
from scheduler import Scheduler, get_phase, PHASE_LABEL
import database as db
from backtest import Backtester

# AI 数据桥接模块（可选，导入失败不影响核心功能）
try:
    import tdx_provider
except ImportError:
    tdx_provider = None
try:
    import lhb_provider
except ImportError:
    lhb_provider = None
try:
    import mx_industry
except ImportError:
    mx_industry = None

STATE = {
    "lock": threading.Lock(),
    "phase": "closed", "phase_label": "休市", "server_time": "",
    "indices": {}, "realtime": {}, "candidates": [],
    "overnight_picks": [], "overnight_date": "",
    "last_screen_time": "", "last_screen_tag": "", "selected": None,
    "sentiment": {}, "sectors": [],
}

db.init_db()
cfg = cfg_mod.load_config()
# 导入默认自选股
# db.seed_default_watchlist(cfg.get("universe", {}).get("watchlist", []))  # 禁用自动导入，由用户手动添加
fetcher = Fetcher(cfg)
screener = Screener(cfg, fetcher)
notifier = Notifier(cfg)
scheduler = Scheduler(cfg, fetcher, screener, notifier, STATE)
backtester = Backtester(fetcher, notifier)


def _mask(cfg_in):
    """脱敏：复制配置并遮蔽敏感字段。"""
    import copy
    c = copy.deepcopy(cfg_in)
    p = c.get("push", {})
    if isinstance(p.get("email"), dict):
        p["email"]["password"] = "******" if p["email"].get("password") else ""
    if p.get("webhook_url"):
        p["webhook_url"] = p["webhook_url"][:20] + "****"
    return c


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False)
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        # CORS: 允许 file:// 和任意来源（仅本地开发用）
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
        self.wfile.write(body)

    def _send_file_with_cors(self, fp, ctype):
        """带 CORS 头的文件响应。"""
        try:
            with open(fp, "rb") as f:
                body = f.read()
        except Exception:
            self._send(404, {"error": "file not found"})
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        """CORS 预检响应。"""
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Max-Age", "86400")
        self.end_headers()

    def do_GET(self):
        p = urlparse(self.path)
        path = p.path
        qs = parse_qs(p.query)
        if path in ("/", "/index.html"):
            return self._serve_file("index.html", "text/html; charset=utf-8")
        if path.startswith("/static/"):
            return self._serve_static(path[8:])
        if path == "/api/snapshot":
            return self._snapshot()
        if path == "/api/logs":
            return self._send(200, {"logs": notifier.logs})
        if path == "/api/config":
            return self._send(200, _mask(cfg))
        if path.startswith("/api/stock/"):
            code = path.split("/")[-1]
            return self._stock_detail(code)
        if path == "/api/backtest":
            days = int(qs.get("days", ["30"])[0])
            return self._send(200, backtester.get_stats(days))
        if path == "/api/sentiment":
            return self._send(200, fetcher.get_market_sentiment())
        if path == "/api/sectors":
            return self._send(200, fetcher.get_sectors())
        if path.startswith("/api/sector_stocks/"):
            sector_code = path.split("/")[-1]
            return self._sector_stocks(sector_code)
        if path == "/api/watchlist":
            return self._watchlist_with_quotes()
        if path == "/api/history":
            days = int(qs.get("days", ["30"])[0])
            return self._send(200, db.get_history(days))
        if path == "/api/export":
            fmt = qs.get("fmt", ["csv"])[0]
            return self._export(fmt)
        if path == "/api/overnight_pool":
            d = qs.get("date", [None])[0]
            return self._send(200, db.get_overnight_pool(d))
        if path == "/api/search":
            kw = qs.get("q", [""])[0]
            return self._search(kw)
        if path == "/api/screening_history":
            days = int(qs.get("days", ["7"])[0])
            return self._screening_history(days)
        if path == "/api/overnight_pool_history":
            days = int(qs.get("days", ["30"])[0])
            return self._send(200, db.get_overnight_pool_history(days))
        if path == "/api/overnight_pool/add":
            code = qs.get("code", [None])[0]
            date = qs.get("date", [None])[0]
            note = qs.get("note", [""])[0]
            if code:
                db.add_overnight_manual(code, date, note)
                return self._send(200, {"ok": True, "code": code})
            return self._send(400, {"error": "code required"})
        if path == "/api/overnight_pool/remove":
            code = qs.get("code", [None])[0]
            date = qs.get("date", [None])[0]
            if code:
                db.remove_overnight_manual(code, date)
                return self._send(200, {"ok": True, "code": code})
            return self._send(400, {"error": "code required"})
        if path == "/api/overnight_pool/dates":
            return self._send(200, db.get_overnight_dates())
        if path == "/api/signal_accuracy":
            days = int(qs.get("days", ["90"])[0])
            return self._send(200, db.get_signal_accuracy(days))

        # --- AI 数据桥接端点 ---
        if path == "/api/lhb":
            if lhb_provider:
                data = lhb_provider.get_lhb()
                return self._send(200, data if data else {"empty": True, "msg": "龙虎榜数据未加载"})
            return self._send(503, {"error": "lhb_provider not available"})

        if path == "/api/lhb/cross":
            codes_str = qs.get("codes", [""])[0]
            codes = [c.strip() for c in codes_str.split(",") if c.strip()]
            if lhb_provider:
                return self._send(200, lhb_provider.get_lhb_cross(codes))
            return self._send(503, {"error": "lhb_provider not available"})

        if path.startswith("/api/tdx/"):
            code = path.split("/api/tdx/", 1)[1]
            if tdx_provider:
                data = tdx_provider.get_quote(code)
                return self._send(200, data if data else {"empty": True, "code": code})
            return self._send(503, {"error": "tdx_provider not available"})

        if path.startswith("/api/industry/"):
            code = path.split("/api/industry/", 1)[1]
            if mx_industry:
                items = mx_industry.get_industry(code)
                preferred = mx_industry.get_preferred_industry(code)
                return self._send(200, {"code": code, "preferred": preferred, "all": items})
            return self._send(503, {"error": "mx_industry not available"})

        if path == "/api/industry/stats":
            if mx_industry:
                return self._send(200, {"loaded": mx_industry.is_loaded(), "count": mx_industry.loaded_count()})
            return self._send(503, {"error": "mx_industry not available"})
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        p = urlparse(self.path)
        path = p.path
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length) if length else b""
        try:
            data = json.loads(raw.decode("utf-8")) if raw else {}
        except Exception:
            data = {}
        if path == "/api/config":
            return self._update_config(data)
        if path == "/api/select":
            code = data.get("code")
            with STATE["lock"]:
                STATE["selected"] = code
            return self._send(200, {"ok": True, "selected": code})
        if path == "/api/force_screen":
            scheduler.force_screen()
            return self._send(200, {"ok": True})
        if path == "/api/watchlist/add":
            code = data.get("code", "")
            name = data.get("name", "")
            note = data.get("note", "")
            if code:
                db.add_watch(code, name, note)
                return self._send(200, {"ok": True})
            return self._send(400, {"error": "code required"})
        if path == "/api/watchlist/remove":
            code = data.get("code", "")
            if code:
                db.remove_watch(code)
                return self._send(200, {"ok": True})
            return self._send(400, {"error": "code required"})
        if path == "/api/backtest/run":
            pool_date = data.get("date")
            count = backtester.run_backtest(pool_date)
            return self._send(200, {"ok": True, "count": count})

        # --- AI 数据注入端点 ---
        if path == "/api/ai/inject":
            inject_type = data.get("type", "")
            payload = data.get("payload", {})

            if inject_type == "lhb" and lhb_provider:
                lhb_provider.inject_lhb(payload)
                return self._send(200, {"ok": True, "type": "lhb"})

            if inject_type == "tdx" and tdx_provider:
                # payload: {code: tdx_response, ...}
                tdx_provider.batch_inject(payload)
                return self._send(200, {"ok": True, "type": "tdx", "codes": list(payload.keys())})

            if inject_type == "tdx_single" and tdx_provider:
                code = data.get("code", "")
                tdx_provider.inject_quote(code, payload)
                return self._send(200, {"ok": True, "type": "tdx", "code": code})

            if inject_type == "industry" and mx_industry:
                # payload: {code: [[system, name, date], ...], ...}
                mx_industry.batch_inject(payload)
                return self._send(200, {"ok": True, "type": "industry", "count": len(payload)})

            if inject_type == "industry_single" and mx_industry:
                code = data.get("code", "")
                mx_industry.inject_industry(code, payload)
                return self._send(200, {"ok": True, "type": "industry", "code": code})

            return self._send(400, {"error": "unknown inject type or provider unavailable"})

        return self._send(404, {"error": "not found"})

    # ----------------- 路由实现 -----------------
    def _serve_file(self, name, ctype):
        fp = os.path.join(WEB_DIR, name)
        if not os.path.exists(fp):
            return self._send(404, {"error": "file not found: %s" % name})
        with open(fp, "rb") as f:
            self._send(200, f.read(), ctype)

    def _serve_static(self, name):
        fp = os.path.join(WEB_DIR, name)
        if not os.path.exists(fp) or ".." in name:
            return self._send(404, {"error": "not found"})
        ext = os.path.splitext(name)[1]
        ctype = {"js": "application/javascript", "css": "text/css",
                 "png": "image/png", "svg": "image/svg+xml"}.get(ext, "application/octet-stream")
        with open(fp, "rb") as f:
            self._send(200, f.read(), ctype)

    def _snapshot(self):
        with STATE["lock"]:
            snap = {
                "server_time": STATE["server_time"],
                "phase": STATE["phase"],
                "phase_label": STATE["phase_label"],
                "indices": STATE["indices"],
                "candidates": STATE["candidates"],
                "overnight_picks": STATE["overnight_picks"],
                "overnight_date": STATE["overnight_date"],
                "last_screen_time": STATE["last_screen_time"],
                "last_screen_tag": STATE["last_screen_tag"],
                "selected": STATE["selected"],
                "sentiment": STATE.get("sentiment") or fetcher.get_market_sentiment(),
                "sectors": STATE.get("sectors") or fetcher.get_sectors(),
                "config": _mask(cfg),
                "logs": notifier.logs[-50:],
            }
        self._send(200, snap)

    def _export(self, fmt="csv"):
        with STATE["lock"]:
            candidates = list(STATE.get("candidates", []))
        if not candidates:
            return self._send(200, {"error": "no data"})
        if fmt == "json":
            return self._send(200, candidates)
        # CSV
        import csv as csv_mod
        import io as io_mod
        buf = io_mod.StringIO()
        w = csv_mod.writer(buf)
        w.writerow(["排名", "名称", "代码", "现价", "涨跌幅%", "振幅%", "换手%",
                     "量比", "流通市值(亿)", "评分", "信号"])
        for i, c in enumerate(candidates):
            w.writerow([i + 1, c["name"], c["code"], c["price"],
                        round(c["pct"], 2), round(c["amplitude"], 2),
                        round(c["turnover"], 2), round(c["volume_ratio"], 2),
                        round(c.get("float_mv", 0), 0), round(c["score"], 1),
                        "; ".join(c.get("reasons", []))])
        body = buf.getvalue().encode("utf-8-sig")
        self.send_response(200)
        self.send_header("Content-Type", "text/csv; charset=utf-8")
        self.send_header("Content-Disposition", "attachment; filename=candidates.csv")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _stock_detail(self, code):
        try:
            detail = screener.analyze(code)
        except Exception as e:
            detail = None
        if detail is None:
            return self._send(404, {"error": "无数据: %s" % code})
        self._send(200, detail)

    def _watchlist_with_quotes(self):
        """自选股列表 + 实时行情。"""
        wl = db.get_watchlist()
        if not wl:
            return self._send(200, [])
        codes = [w["code"] for w in wl]
        rt = fetcher.get_realtime(codes)
        for w in wl:
            q = rt.get(w["code"], {})
            w["price"] = q.get("price", 0)
            w["pct"] = q.get("pct", 0)
            w["change"] = q.get("change", 0)
            w["turnover"] = q.get("turnover", 0)
            w["volume_ratio"] = q.get("volume_ratio", 0)
            if not w.get("name"):
                w["name"] = q.get("name", w["code"])
        return self._send(200, wl)

    def _sector_stocks(self, sector_code):
        """获取板块内个股列表。sector_code 如 new_ysjs。"""
        try:
            stocks = fetcher.get_sector_stocks(sector_code)
            return self._send(200, stocks)
        except Exception as e:
            return self._send(200, [])

    def _update_config(self, data):
        global cfg, scheduler
        try:
            new = cfg_mod._deep_merge(cfg, data)
            cfg_mod.save_config(new)
            cfg = new
            # 调度相关参数即时生效需重启；此处刷新实时引用并立即重选
            scheduler.cfg = cfg
            scheduler.refresh = cfg["refresh"]
            scheduler.trading = cfg["trading"]
            scheduler.fetcher.cfg = cfg
            scheduler.screener.cfg = cfg
            scheduler.screener.scfg = cfg["screen"]
            scheduler.screener.weights = cfg["weights"]
            scheduler.force_screen()
            notifier.log("配置已更新并即时重选", "INFO")
            return self._send(200, {"ok": True, "cfg": _mask(cfg)})
        except Exception as e:
            return self._send(500, {"error": str(e)})

    def _search(self, keyword):
        """股票搜索：支持代码/名称/拼音模糊匹配，从本地缓存+行业索引查找。"""
        kw = keyword.strip()
        if not kw or len(kw) < 1:
            return self._send(200, [])
        kw_lower = kw.lower()
        matched = []

        # 1. 从本地索引查找（优先本地，快速返回）
        ind = fetcher.get_industry_index(allow_network=False)
        if not ind:
            ind = fetcher.get_industry_index(allow_network=True)
        for code, raw_entry in ind.items():
            if len(matched) >= 50:
                break
            # 兼容 str 和 {_n, _p} 两种格式
            if isinstance(raw_entry, dict):
                name = raw_entry.get('_n', code)
                pinyin = raw_entry.get('_p', '')
            else:
                name = raw_entry or code
                pinyin = ''
            if (kw_lower in code.lower() or kw_lower in name.lower() or
                (pinyin and kw_lower in pinyin.lower())):
                if not any(m["code"] == code for m in matched):
                    matched.append({"code": code, "name": name})

        # 2. 补充自选股数据库中的代码
        wl_codes = [w["code"] for w in db.get_watchlist()]
        for code in wl_codes:
            if len(matched) >= 50:
                break
            if kw_lower in code.lower():
                if not any(m["code"] == code for m in matched):
                    matched.append({"code": code, "name": ind.get(code, "")})

        # 3. 代码精确匹配（如直接输入完整代码）
        if kw in ind:
            if not any(m["code"] == kw for m in matched):
                matched.insert(0, {"code": kw, "name": ind[kw]})

        # 4. 取实时行情填充 price/pct
        if matched:
            try:
                rt = fetcher.get_realtime([m["code"] for m in matched[:30]])
                for m in matched:
                    q = rt.get(m["code"], {})
                    m["price"] = q.get("price", 0)
                    m["pct"] = q.get("pct", 0)
                    if not m["name"]:
                        m["name"] = q.get("name", ind.get(m["code"], m["code"]))
            except Exception:
                for m in matched:
                    m["price"] = 0
                    m["pct"] = 0
        
        # 移除无效结果
        matched = [m for m in matched if m.get("name") and m.get("name") != m.get("code")]
        return self._send(200, matched[:30])

    def _screening_history(self, days):
        """选股历史汇总：按日期聚合，展示每日候选数量和 top 评分。"""
        rows = db.get_history(days)
        by_date = {}
        for r in rows:
            d = r["screen_date"]
            if d not in by_date:
                by_date[d] = {"date": d, "count": 0, "top_score": 0, "top_stock": "", "tag": ""}
            by_date[d]["count"] += 1
            if r.get("score", 0) > by_date[d]["top_score"]:
                by_date[d]["top_score"] = r["score"]
                by_date[d]["top_stock"] = r.get("name", "")
                by_date[d]["tag"] = r.get("tag", "")
        daily = sorted(by_date.values(), key=lambda x: x["date"])
        return self._send(200, {"daily": daily, "total_records": len(rows)})

    def log_message(self, fmt, *args):
        pass  # 静默访问日志


def main():
    host = cfg["server"]["host"]
    port = int(cfg["server"]["port"])
    scheduler.start()
    server = ThreadingHTTPServer((host, port), Handler)
    notifier.log("看板服务启动: http://%s:%d" % (host, port))
    print("隔夜持股看板已启动 -> http://localhost:%d" % port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        scheduler.stop()
        server.shutdown()


if __name__ == "__main__":
    main()
