"""把截图区域打成 ASCII 灰度图 (0-9), 便于精确定位小元素
用法: uv run tools/dump.py <png> x1,y1,x2,y2 [步长=1]
"""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cal_diff import read_png  # noqa: E402

path = sys.argv[1]
x1, y1, x2, y2 = [int(v) for v in sys.argv[2].split(",")]
step = int(sys.argv[3]) if len(sys.argv) > 3 else 1
w, h, px = read_png(path)
print("%s box=(%d,%d,%d,%d)" % (os.path.basename(path), x1, y1, x2, y2))
header = "    " + "".join(str((x // 10) % 10) for x in range(x1, x2, step))
print(header)
print("    " + "".join(str(x % 10) for x in range(x1, x2, step)))
for y in range(y1, y2, step):
    row = ""
    for x in range(x1, x2, step):
        i = (y * w + x) * 4
        v = (px[i] + px[i + 1] + px[i + 2]) // 3
        row += str(min(9, (255 - v) * 10 // 256))  # 0=白 9=黑
    print("%4d%s" % (y, row))
