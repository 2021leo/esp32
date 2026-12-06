"""统计截图中指定区域的像素颜色 (找指针颜色特征用)
用法: uv run tools/sample.py <png> x1,y1,x2,y2
"""
import sys
import os
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cal_diff import read_png  # noqa: E402

path = sys.argv[1]
x1, y1, x2, y2 = [int(v) for v in sys.argv[2].split(",")]
w, h, px = read_png(path)
c = Counter()
for y in range(y1, y2):
    for x in range(x1, x2):
        i = (y * w + x) * 4
        c[(px[i], px[i + 1], px[i + 2])] += 1
print(path, "box=(%d,%d,%d,%d)" % (x1, y1, x2, y2))
for color, n in c.most_common(20):
    print("  rgb%-15s x%d" % (str(color), n))
