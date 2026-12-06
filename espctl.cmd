@echo off
rem espctl 快捷入口: espctl ping / espctl text hello / espctl live
uv run --quiet "%~dp0espctl.py" %*
