# -*- coding: utf-8 -*-
"""入口：启动隔夜持股看板系统（后端服务 + 后台调度）。"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "src"))

from server import main

if __name__ == "__main__":
    main()
