# -*- coding: utf-8 -*-
"""
推送模块：可插拔通知。
- method=log：写入内存日志 + data/push.log（默认，零依赖）
- method=webhook：POST JSON 到企业微信/飞书群机器人
- method=email：通过 SMTP 发送邮件
支持事件：overnight_ready（隔夜选股完成）、big_change（候选大幅波动）
"""

import json
import os
import time
import threading

try:
    import config as cfg_mod
except Exception:
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import config as cfg_mod

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(HERE, "..", "data")
LOG_FILE = os.path.join(DATA_DIR, "push.log")


class Notifier:
    def __init__(self, cfg):
        self.cfg = cfg
        self.push = cfg.get("push", {})
        self.enabled = self.push.get("enabled", True)
        self.method = self.push.get("method", "log")
        self.logs = []          # 内存日志（保留最近 200 条）
        self.lock = threading.Lock()
        os.makedirs(DATA_DIR, exist_ok=True)

    def log(self, msg, level="INFO"):
        ts = time.strftime("%Y-%m-%d %H:%M:%S")
        entry = {"ts": ts, "level": level, "msg": msg}
        with self.lock:
            self.logs.append(entry)
            if len(self.logs) > 200:
                self.logs = self.logs[-200:]
        try:
            with open(LOG_FILE, "a", encoding="utf-8") as f:
                f.write("[%s][%s] %s\n" % (ts, level, msg))
        except Exception:
            pass
        return entry

    def notify(self, event, payload):
        """触发一次推送。payload 为结构化内容，自动转为文本。"""
        if not self.enabled:
            return
        text = self._format(event, payload)
        # 内存/文件日志始终记录
        self.log("[%s] %s" % (event, text), "PUSH")
        if self.method == "webhook":
            self._webhook(event, payload, text)
        elif self.method == "email":
            self._email(event, text)

    def _format(self, event, payload):
        if event == "overnight_ready":
            picks = payload.get("picks", [])
            lines = ["【隔夜持股 · 盘后选股完成】生成时间：%s" % payload.get("time", "")]
            for i, p in enumerate(picks[:10], 1):
                lines.append("%d. %s(%s) 评分%.1f 现%.2f 涨%.2f%%" % (
                    i, p.get("name"), p.get("code"), p.get("score"),
                    p.get("price"), p.get("pct")))
            return "\n".join(lines)
        if event == "big_change":
            p = payload.get("stock", {})
            return "【异动提醒】%s(%s) 当前涨跌幅 %.2f%%（阈值 %.2f%%）" % (
                p.get("name"), p.get("code"), p.get("pct"), payload.get("threshold", 0))
        return json.dumps(payload, ensure_ascii=False)

    def _webhook(self, event, payload, text):
        import urllib.request
        url = self.push.get("webhook_url", "")
        if not url:
            self.log("webhook_url 未配置，跳过", "WARN")
            return
        data = json.dumps({"msgtype": "text", "text": {"content": text}}).encode("utf-8")
        try:
            req = urllib.request.Request(url, data=data,
                                        headers={"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=10)
        except Exception as e:
            self.log("webhook 发送失败: %s" % e, "ERROR")

    def _email(self, event, text):
        try:
            import smtplib
            from email.mime.text import MimeText
            e = self.push.get("email", {})
            msg = MimeText(text, "plain", "utf-8")
            msg["Subject"] = "隔夜持股看板 · %s" % event
            msg["From"] = e.get("user", "")
            msg["To"] = e.get("to", "")
            with smtplib.SMTP_SSL(e.get("smtp_host"), int(e.get("smtp_port", 465))) as s:
                s.login(e.get("user"), e.get("password"))
                s.sendmail(e.get("user"), [e.get("to")], msg.as_string())
        except Exception as ex:
            self.log("邮件发送失败: %s" % ex, "ERROR")
