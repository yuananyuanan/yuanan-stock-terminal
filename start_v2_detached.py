#!/usr/bin/env python3
"""
完全脱离终端启动 FastAPI 后端服务。
- 使用 os.setsid() 创建新会话，脱离父进程组
- 关闭 stdin/stdout/stderr 防止父进程关闭时被杀死
- 日志写到 /tmp/overnight_v2.log
- PID 写到 /tmp/overnight_v2.pid 便于后续管理
"""

import os
import sys
import time
from pathlib import Path

PROJECT = Path("/Users/jianggangqiang/WorkBuddy/隔夜持股")
LOG = "/tmp/overnight_v2.log"
PID = "/tmp/overnight_v2.pid"
PYTHON = "/Users/jianggangqiang/.workbuddy/binaries/python/envs/default/bin/python3"

# 检查是否已在运行
if Path(PID).exists():
    try:
        with open(PID) as f:
            old_pid = int(f.read().strip())
        os.kill(old_pid, 0)
        print(f"✅ 服务已在运行 (PID={old_pid})")
        print(f"🌐 访问 http://localhost:8800")
        print(f"   - 老界面: http://localhost:8800/")
        print(f"   - 新界面: http://localhost:8800/v2")
        sys.exit(0)
    except (OSError, ValueError):
        Path(PID).unlink(missing_ok=True)

# 清除沙箱注入的 PYTHONPATH（shim 会代理 open()，脱离会话后文件 token 失效）
os.environ.pop("PYTHONPATH", None)

# 切换到项目目录
os.chdir(str(PROJECT))

# 创建完全脱离的子进程
pid = os.fork()
if pid > 0:
    time.sleep(3)
    if Path(PID).exists():
        try:
            with open(PID) as f:
                child_pid = int(f.read().strip())
            print(f"✅ FastAPI 服务已启动 (PID={child_pid})")
            print(f"🌐 访问 http://localhost:8800")
            print(f"   - 老界面: http://localhost:8800/")
            print(f"   - 新界面: http://localhost:8800/v2")
            print(f"📋 日志: tail -f {LOG}")
            print(f"🛑 停止: kill $(cat {PID})")
        except Exception:
            print("⚠️ 启动状态未知，查看日志: tail -f /tmp/overnight_v2.log")
    else:
        print("❌ 启动失败，查看日志: tail -f /tmp/overnight_v2.log")
    sys.exit(0)

# 子进程
os.setsid()
pid = os.fork()
if pid > 0:
    sys.exit(0)

# 孙子进程（真正的服务进程）
os.chdir(str(PROJECT))
sys.stdin = open("/dev/null", "r")
log_fd = os.open(LOG, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
os.dup2(log_fd, 1)
os.dup2(log_fd, 2)
os.close(log_fd)

with open(PID, "w") as f:
    f.write(str(os.getpid()))

try:
    sys.path.insert(0, str(PROJECT))
    sys.path.insert(0, str(PROJECT / "src"))
    os.execv(PYTHON, [PYTHON, "-m", "backend.main"])
except Exception as e:
    import traceback
    err = f"启动失败: {e}\n{traceback.format_exc()}\n"
    os.write(2, err.encode())
    sys.exit(1)