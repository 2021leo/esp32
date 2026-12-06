"""慢速小步走到指定"鼠标单位"坐标 (无加速度, 走完截图)
用法: uv run tools/servo.py x,y [截图名]
"""
# /// script
# requires-python = ">=3.9"
# dependencies = ["pyserial>=3.5"]
# ///
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import espctl  # noqa: E402
import phone_shot  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "shots")
STEP = 3
PAUSE = 0.008

tx, ty = [int(v) for v in sys.argv[1].split(",")]
name = sys.argv[2] if len(sys.argv) > 2 else "servo.png"

with espctl.Board() as board:
    board.move(-5000, -5000)
    time.sleep(0.2)
    cx = cy = 0
    while cx != tx or cy != ty:
        dx = max(-STEP, min(STEP, tx - cx))
        dy = max(-STEP, min(STEP, ty - cy))
        board.move(dx, dy)
        cx, cy = cx + dx, cy + dy
        time.sleep(PAUSE)
    time.sleep(0.5)
    wins = phone_shot.find_window(phone_shot.DEFAULT_TITLE)
    phone_shot.capture(wins[0], os.path.join(OUT, name))
    print("saved", os.path.join(OUT, name), "at units", (cx, cy))
