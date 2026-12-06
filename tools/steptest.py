"""逐步对照实验: reset -> +300,+300 -> 再 +300,+300, 每步截图找指针
用法: uv run tools/steptest.py
"""
# /// script
#你好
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


def shot(name):
    wins = phone_shot.find_window(phone_shot.DEFAULT_TITLE)
    phone_shot.capture(wins[0], os.path.join(OUT, name))
    print("saved", name)


with espctl.Board() as board:
    board.move(-5000, -5000)
    time.sleep(1.0)
    shot("st0.png")
    board.move(300, 300)
    time.sleep(1.0)
    shot("st1.png")
    board.move(300, 300)
    time.sleep(1.0)
    shot("st2.png")
