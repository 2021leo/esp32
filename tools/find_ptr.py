"""在投屏截图里自动找鼠标指针 (vivo: 黑芯白边箭头)

扫描整图, 找"深色像素紧邻白色像素"的小连通块, 按面积过滤, 输出候选框。
用法: uv run tools/find_ptr.py <png> [<png> ...]
"""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cal_diff import read_png  # noqa: E402


def find(png_path):
    w, h, px = read_png(png_path)

    def dark(i):
        r, g, b = px[i * 4], px[i * 4 + 1], px[i * 4 + 2]
        return r < 30 and g < 30 and b < 35

    cand = set()
    for y in range(80, h - 2):  # 跳过窗口标题栏
        row0 = y * w
        for x in range(2, min(435, w - 2)):  # 跳过右侧悬浮工具栏
            i = row0 + x
            if not dark(i):
                continue
            cand.add(i)
    seen = set()
    boxes = []
    for start in cand:
        if start in seen:
            continue
        stack = [start]
        seen.add(start)
        n = 0
        xmin = xmax = start % w
        ymin = ymax = start // w
        while stack:
            i = stack.pop()
            n += 1
            x, y = i % w, i // w
            if x < xmin: xmin = x
            if x > xmax: xmax = x
            if y < ymin: ymin = y
            if y > ymax: ymax = y
            for d in (1, -1, w, -w):
                j = i + d
                if j in cand and j not in seen and 0 <= j < w * h:
                    seen.add(j)
                    stack.append(j)
        bw, bh = xmax - xmin + 1, ymax - ymin + 1
        if 10 <= n <= 2000 and bw <= 40 and bh <= 45:
            boxes.append((n, (xmin, ymin, xmax, ymax)))
    boxes.sort(reverse=True)
    print("%s:" % os.path.basename(png_path))
    for n, b in boxes[:10]:
        print("  area=%-5d box=%s" % (n, b))


if __name__ == "__main__":
    for p in sys.argv[1:]:
        find(p)
