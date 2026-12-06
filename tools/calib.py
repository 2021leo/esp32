"""标定 BLE 鼠标: 把指针用小步走到若干"鼠标单位"路标点, 每处截图.

用法: py -I tools/calib.py x,y [x,y ...]
默认路标: 0,0  800,800  800,400
输出: shots/cal0.png cal1.png ... 并打印每个路标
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

STEP = 2      # 每次移动的鼠标单位 (保证屏幕上合成速度 <450px/s)
PAUSE = 0.008

OUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "shots")


def walk(board, cx, cy, tx, ty):
    """从 (cx,cy) 小步走到 (tx,ty), 返回新位置"""
    while cx != tx or cy != ty:
        dx = max(-STEP, min(STEP, tx - cx))
        dy = max(-STEP, min(STEP, ty - cy))
        board.move(dx, dy)
        cx, cy = cx + dx, cy + dy
        if PAUSE:
            time.sleep(PAUSE)
    return cx, cy


def shot(name):
    wins = phone_shot.find_window(phone_shot.DEFAULT_TITLE)
    if not wins:
        print("找不到投屏窗口")
        sys.exit(1)
    out = os.path.join(OUT_DIR, name)
    phone_shot.capture(wins[0], out)
    print("saved %s" % out)


def main():
    points = []
    for a in sys.argv[1:]:
        x, y = a.split(",")
        points.append((int(x), int(y)))
    if not points:
        points = [(0, 0), (800, 800), (800, 400)]
    with espctl.Board() as board:
        board.move(-5000, -5000)  # 撞到左上角 (钳在 0,0)
        time.sleep(0.2)
        cx = cy = 0
        for i, (tx, ty) in enumerate(points):
            cx, cy = walk(board, cx, cy, tx, ty)
            time.sleep(0.6)  # 等指针动画停稳
            shot("cal%d.png" % i)
            print("waypoint %d = (%d,%d)" % (i, tx, ty))


if __name__ == "__main__":
    main()
