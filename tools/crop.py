"""裁剪并放大截图区域, 方便肉眼看细节

用法: uv run tools/crop.py <png> x1,y1,x2,y2 [倍数=3] [输出.png]
"""
import os
import struct
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cal_diff import read_png  # noqa: E402


def write_png(path, w, h, rgba):
    raw = bytearray()
    stride = w * 4
    for y in range(h):
        raw += b"\x00" + rgba[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")
        f.write(chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)))
        f.write(chunk(b"IDAT", zlib.compress(bytes(raw), 6)))
        f.write(chunk(b"IEND", b""))


def main():
    src = sys.argv[1]
    x1, y1, x2, y2 = [int(v) for v in sys.argv[2].split(",")]
    scale = int(sys.argv[3]) if len(sys.argv) > 3 else 3
    out = sys.argv[4] if len(sys.argv) > 4 else os.path.join(os.path.dirname(os.path.abspath(src)), "crop.png")
    w, h, px = read_png(src)
    x1, y1 = max(x1, 0), max(y1, 0)
    x2, y2 = min(x2, w), min(y2, h)
    cw, ch = x2 - x1, y2 - y1
    ow, oh = cw * scale, ch * scale
    big = bytearray(ow * oh * 4)
    for y in range(ch):
        row = px[(y1 + y) * w * 4 + x1 * 4:(y1 + y) * w * 4 + x2 * 4]
        # 逐行放大
        for dy in range(scale):
            dst_y = y * scale + dy
            for x in range(cw):
                pix = row[x * 4:x * 4 + 4]
                for dx in range(scale):
                    i = (dst_y * ow + x * scale + dx) * 4
                    big[i:i + 4] = pix
    write_png(out, ow, oh, big)
    print("%s %dx%d (from %s box=(%d,%d,%d,%d))" % (out, ow, oh, src, x1, y1, x2, y2))


if __name__ == "__main__":
    main()
