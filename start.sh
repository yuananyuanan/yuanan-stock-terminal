#!/bin/bash
# 隔夜持股看板 — 一键启动脚本
# 用法： bash start.sh  或  ./start.sh

# 后台守护进程启动（不会因 shell 退出被杀）
cd "$(dirname "${BASH_SOURCE[0]}")"
/Users/jianggangqiang/.workbuddy/binaries/python/versions/3.13.12/bin/python3 start_detached.py

sleep 3

URL="http://localhost:8800"
echo ""
echo "================================================"
echo "🌐 打开 $URL"
echo "================================================"

# macOS 打开默认浏览器
open "$URL" 2>/dev/null || echo "请手动访问：$URL"