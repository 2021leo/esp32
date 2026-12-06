"""测试指针显示时机: 走到目标点, 不同延迟各截一张
用法: uv run tools/ptrtest.py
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
STEP = 2


def walk(board, cx, cy, tx, ty):
    while cx != tx or cy != ty:
        dx = max(-STEP, min(STEP, tx - cx))
        dy = max(-STEP, min(STEP, ty - cy))
        board.move(dx, dy)
        cx, cy = cx + dx, cy + dy
        time.sleep(0.008)
    return cx, cy


def shot(name):
    wins = phone_shot.find_window(phone_shot.DEFAULT_TITLE)
    phone_shot.capture(wins[0], os.path.join(OUT, name))
    print("saved", name)


with espctl.Board() as board:
    board.move(-5000, -5000)
    time.sleep(0.2)
    walk(board, 0, 0, 500, 500)
    shot("pt0_immediate.png")
    time.sleep(3)
    shot("pt1_after3s.png")
