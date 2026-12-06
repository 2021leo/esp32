# /// script
# requires-python = ">=3.9"
# dependencies = ["pyserial>=3.5"]
# ///
"""用相对鼠标做绝对定位 (触摸屏不被系统接受时的备选方案).

Android 会给鼠标移动加指针加速, 但速度低于约 450px/s 时不加。
所以: 先大幅负向移动把指针撞到屏幕左上角 (位置被钳在 0,0), 停 150ms 让速度估计清零,
再一小步一小步 (每步 <=3px, 合成速度 <450px/s) 走到目标点, 然后单击。

用法: uv run tools/mouse_goto.py <x> <y> [--no-click] [--size 1080x2400]
坐标是手机屏幕像素。
"""
import sys
import time

sys.path.insert(0, r"E:\esp32")
import espctl  # noqa: E402

STEP = 3       # 每步像素
PAUSE = 0.006  # 每步之后的停顿


def goto(board, x, y, click=True):
    t0 = time.time()
    board.run("move -5000 -5000")   # 撞到左上角
    time.sleep(0.15)
    left, up = x, y
    n = 0
    while left > 0 or up > 0:
        dx, dy = min(STEP, left), min(STEP, up)
        board.run("move %d %d" % (dx, dy))
        left, up = left - dx, up - dy
        n += 1
        time.sleep(PAUSE)
    if click:
        board.run("click left")
    return n, time.time() - t0


def main():
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    click = "--no-click" not in sys.argv
    x, y = int(a[0]), int(a[1])
    with espctl.Board() as board:
        n, sec = goto(board, x, y, click)
    print("移动 %d 步, 用时 %.1f 秒, 目标 (%d, %d), %s" % (n, sec, x, y, "已单击" if click else "未单击"))


if __name__ == "__main__":
    main()
