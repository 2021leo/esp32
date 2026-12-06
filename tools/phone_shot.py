"""抓取电脑上"手机屏幕"投屏窗口的画面 (窗口级截图, 被挡住也能抓).

用 Win32 PrintWindow 直接让窗口把自己画到一张位图上, 不依赖窗口是否在最前.
给自动验证用: 发完控制指令后截一张, 就能看到手机上的实际效果.

用法: py phone_shot.py [输出.png] [--title 手机屏幕]
输出: 图片路径, 以及窗口位置和大小 (像素)
"""
import ctypes
import sys
from ctypes import wintypes

DEFAULT_TITLE = "手机屏幕"
DEFAULT_OUT = r"E:\esp32\shots\phone.png"
PW_RENDERFULLCONTENT = 0x00000002

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
user32.SetProcessDPIAware()


class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", ctypes.c_long), ("biHeight", ctypes.c_long),
                ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", ctypes.c_long), ("biYPelsPerMeter", ctypes.c_long),
                ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]


def find_window(title):
    """按标题完全匹配找可见的顶层窗口, 找不到再按包含匹配"""
    exact, partial = [], []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        if n:
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            if buf.value == title:
                exact.append(hwnd)
            elif title in buf.value:
                partial.append(hwnd)
        return True

    user32.EnumWindows(cb, 0)
    return exact or partial


def capture(hwnd, out):
    rect = RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    w, h = rect.right - rect.left, rect.bottom - rect.top
    hdc_win = user32.GetWindowDC(hwnd)
    hdc_mem = gdi32.CreateCompatibleDC(hdc_win)
    bmp = gdi32.CreateCompatibleBitmap(hdc_win, w, h)
    gdi32.SelectObject(hdc_mem, bmp)
    ok = user32.PrintWindow(hwnd, hdc_mem, PW_RENDERFULLCONTENT)
    bi = BITMAPINFOHEADER()
    bi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bi.biWidth, bi.biHeight, bi.biPlanes, bi.biBitCount, bi.biCompression = w, -h, 1, 32, 0
    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(hdc_mem, bmp, 0, h, buf, ctypes.byref(bi), 0)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(hdc_mem)
    user32.ReleaseDC(hwnd, hdc_win)
    _write_png(out, w, h, buf)
    return ok, w, h, (rect.left, rect.top)


def _write_png(path, w, h, buf):
    """不依赖 Pillow: BGRA -> RGBA, 逐行滤波后写 PNG (zlib)"""
    import struct
    import zlib
    raw = bytearray()
    src = buf.raw
    for y in range(h):
        row = src[y * w * 4:(y + 1) * w * 4]
        rgba = bytearray(len(row))
        rgba[0::4], rgba[2::4] = row[2::4], row[0::4]
        rgba[1::4], rgba[3::4] = row[1::4], b"\xff" * w
        raw += b"\x00" + rgba

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")
        f.write(chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)))
        f.write(chunk(b"IDAT", zlib.compress(bytes(raw), 6)))
        f.write(chunk(b"IEND", b""))


def main():
    args = sys.argv[1:]
    title = DEFAULT_TITLE
    out = DEFAULT_OUT
    if "--title" in args:
        i = args.index("--title")
        title = args[i + 1]
        del args[i:i + 2]
    if args:
        out = args[0]
    wins = find_window(title)
    if not wins:
        print("找不到标题为 %r 的窗口" % title)
        return 1
    ok, w, h, pos = capture(wins[0], out)
    if not ok:
        print("PrintWindow 失败")
        return 1
    print("%s %dx%d at %s" % (out, w, h, pos))
    return 0


if __name__ == "__main__":
    sys.exit(main())
