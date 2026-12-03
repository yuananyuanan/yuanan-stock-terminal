#!/usr/bin/env python3
"""
完全脱离终端启动隔夜持股看板服务。
- 使用 os.setsid() 创建新会话，脱离父进程组
- 关闭 stdin/stdout/stderr 防止父进程关闭时被杀死
- 日志写到 /tmp/overnight_stock.log
- PID 写到 /tmp/overnight_stock.pid 便于后续管理
"""

import os
import sys
import time
import subprocess
from pathlib import Path

PROJECT = Path("/Users/jianggangqiang/WorkBuddy/隔夜持股")
LOG = "/tmp/overnight_stock.log"
PID = "/tmp/overnight_stock.pid"

# 检查是否已在运行
if Path(PID).exists():
    try:
        with open(PID) as f:
            old_pid = int(f.read().strip())
        # 验证进程是否真的存在
        os.kill(old_pid, 0)
        print(f"✅ 服务已在运行 (PID={old_pid})")
        print(f"🌐 访问 http://localhost:8800")
        sys.exit(0)
    except (OSError, ValueError):
        # PID 文件过期或进程不存在
        Path(PID).unlink(missing_ok=True)

# 切换到项目目录
os.chdir(str(PROJECT))

# 创建完全脱离的子进程
pid = os.fork()
if pid > 0:
    # 父进程：等待子进程启动
    time.sleep(3)
    if Path(PID).exists():
        try:
            with open(PID) as f:
                child_pid = int(f.read().strip())
            print(f"✅ 服务已启动 (PID={child_pid})")
            print(f"🌐 访问 http://localhost:8800")
            print(f"📋 日志: tail -f {LOG}")
            print(f"🛑 停止: kill $(cat {PID})")
        except Exception:
            print("⚠️ 启动状态未知，查看日志: tail -f /tmp/overnight_stock.log")
    else:
        print("❌ 启动失败，查看日志: tail -f /tmp/overnight_stock.log")
    sys.exit(0)

# 子进程
# 1. 创建新会话（脱离父进程组）
os.setsid()
# 2. 第二次 fork（确保永远不会被原会话的前台进程组接收 SIGHUP）
pid = os.fork()
if pid > 0:
    sys.exit(0)

# 孙子进程（真正的服务进程）
# 3. 重置工作目录
os.chdir(str(PROJECT))
# 4. 重定向标准 IO 到日志文件 + 黑洞
sys.stdin = open("/dev/null", "r")
log_fd = os.open(LOG, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
os.dup2(log_fd, 1)  # stdout
os.dup2(log_fd, 2)  # stderr
os.close(log_fd)

# 5. 写入 PID
with open(PID, "w") as f:
    f.write(str(os.getpid()))

# 6. 启动服务：直接 exec run.py，让其成为服务进程
try:
    # 重置 sys.argv 以便 run.py 的 if __name__ == "__main__" 能触发
    sys.argv = ["run.py"]
    sys.path.insert(0, str(PROJECT))
    with open("run.py") as f:
        code = f.read()
    # execfile-equivalent
    exec(compile(code, "run.py", "exec"), {"__name__": "__main__", "__file__": str(PROJECT / "run.py")})
except Exception as e:
    import traceback
    err = f"启动失败: {e}\n{traceback.format_exc()}\n"
    os.write(2, err.encode())
    sys.exit(1)