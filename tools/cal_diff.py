"""对比 shots/cal0/1/2.png, 输出相邻两图的差异区域 (定位鼠标指针)

仅用 zlib+struct 解析 PNG (IDA/无 Pillow 环境), 找最大连通变化框。
"""
import os
import struct
import sys
import zlib

SHOTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "shots")


def read_png(path):
    with open(path, "rb") as f:
        data = f.read()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    pos = 8
    w = h = None
    idat = b""
    while pos < len(data):
        ln = struct.unpack(">I", data[pos:pos + 4])[0]
        tag = data[pos + 4:pos + 8]
        chunk = data[pos + 8:pos + 8 + ln]
        if tag == b"IHDR":
            w, h, depth, ctype = struct.unpack(">IIBB", chunk[:10])
            assert depth == 8 and ctype == 6, "expect 8-bit RGBA"
        elif tag == b"IDAT":
            idat += chunk
        elif tag == b"IEND":
            break
        pos += 12 + ln
    raw = zlib.decompress(idat)
    stride = w * 4
    # 还原滤波
    out = bytearray(w * h * 4)
    prev = bytearray(stride)
    p = 0
    for y in range(h):
        ft = raw[p]
        p += 1
        line = bytearray(raw[p:p + stride])
        p += stride
        if ft == 1:
            for i in range(4, stride):
                line[i] = (line[i] + line[i - 4]) & 0xFF
        elif ft == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xFF
        elif ft == 3:
            for i in range(stride):
                a = line[i - 4] if i >= 4 else 0
                line[i] = (line[i] + ((a + prev[i]) >> 1)) & 0xFF
        elif ft == 4:
            for i in range(stride):
                a = line[i - 4] if i >= 4 else 0
                b = prev[i]
                c = prev[i - 4] if i >= 4 else 0
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[i] = (line[i] + pr) & 0xFF
        out[y * stride:(y + 1) * stride] = line
        prev = line
    return w, h, out


def diff(a, b):
    w, h, A = a
    _w2, _h2, B = b
    n = w * h
    changed = [0] * h
    xmin, xmax, ymin, ymax, cnt = w, -1, h, -1, 0
    for i in range(n):
        d = (A[i * 4] - B[i * 4]) | (A[i * 4 + 1] - B[i * 4 + 1]) | (A[i * 4 + 2] - B[i * 4 + 2])
        if d:
            cnt += 1
            x, y = i % w, i // w
            if x < xmin: xmin = x
            if x > xmax: xmax = x
            if y < ymin: ymin = y
            if y > ymax: ymax = y
    return cnt, (xmin, ymin, xmax, ymax)


def main():
    imgs = []
    for i in range(3):
        path = os.path.join(SHOTS, "cal%d.png" % i)
        imgs.append(read_png(path))
    for i in range(2):
        cnt, box = diff(imgs[i], imgs[i + 1])
        print("cal%d -> cal%d: %d px changed, box=%s" % (i, i + 1, cnt, box))


if __name__ == "__main__":
    main()
