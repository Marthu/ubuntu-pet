#!/bin/bash
# -E 忽略 PYTHONPATH，避免 ROS 等环境的包混进来。
cd "$(dirname "$(readlink -f "$0")")" && exec .venv/bin/python -E main.py
