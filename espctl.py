# /// script
# requires-python = ">=3.9"
# dependencies = ["pyserial>=3.5"]
# ///
"""espctl - 在电脑上通过 ESP32 控制手机

ESP32 固件: usb_hid_kb/usb_hid_kb.ino (v2: 键盘 + 鼠标 + 系统键 + 触摸)
连接: 电脑 --COM 口(115200)--> ESP32 --USB/OTG--> 手机
      手机画面另外由手机自带的互传功能投到电脑, 本工具只负责发输入

用法: uv run espctl.py [选项] <指令> [参数...]

  ping                         测试连接
  status                       固件版本 / USB / 蓝牙状态
  usbrd                        让手机重新识别一次 USB 设备 (软断开再连接)
  text <内容>                  打字 (仅英文数字符号, \n 表示换行)
  typefile <文件>              把文本文件内容打到手机上
  key <键>                     单键: enter esc backspace tab space up down left right
                               home end pgup pgdn del ins f1..f12, 或单个字符
  combo <修饰键>+<键>          组合键: ctrl+a  ctrl+shift+v  alt+tab
  down <键> / up <键> / upall  按住 / 松开 / 全部松开
  home back menu search        系统键
  volup voldown mute           音量
  play next prev stop          媒体键
  wakeup sleep power           亮屏 / 熄屏 / 电源
  move <dx> <dy>               鼠标相对移动
  click [left|right|middle] [次数]
  wheel <n>                    滚轮, 正=向上翻, 负=向下翻
  drag <dx> <dy>               按住左键拖动
  tap <x> <y>                  在屏幕像素坐标点一下 (用鼠标定位, 约 1~8 秒)
  swipe <x1> <y1> <x2> <y2> [毫秒]
  ttap / tswipe               同上, 但走触摸屏报告 (这台手机实测不认)
  scroll up|down [像素]        滑动屏幕 (down = 手指上滑, 看下面的内容)
  led on|off                   飞机灯
  live                         交互模式: 敲键盘直接发到手机, 输入 /指令 执行其他操作
  size <宽> <高>               保存手机屏幕分辨率 (tap/swipe 换算用)
  port COMx                    保存串口号
  raw <固件指令>                原样发一条固件指令

选项:
  --port COM7                  本次使用的串口 (默认读配置, 再默认 COM7)
  --size 1080x2400             屏幕分辨率, 本次运行有效

配置保存在脚本同目录的 espctl.json。
"""

import json
import os
import sys
import time

import serial

TOUCH_MAX = 32767
MOUSE_STEP = 3     # 相对鼠标定位时每步的像素
MOUSE_PAUSE = 0.004  # 每步之后的停顿 (3px / 一次串口往返 + 4ms, 合成速度低于 450px/s)
DEFAULT_PORT = "COM7"
DEFAULT_SIZE = (1080, 2400)
CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "espctl.json")

# 需要 v2 固件的指令 (v1 只有 ping/status/text/key/combo)
NEED_V2 = {
    "down", "up", "upall", "move", "click", "wheel", "drag", "mdown", "mup",
    "tap", "swipe", "scroll", "home", "back", "menu", "search",
    "volup", "voldown", "mute", "play", "next", "prev", "stop",
    "wakeup", "sleep", "power", "led", "live", "usbrd",
}

KEY_USAGE = {
    "enter": 0x28, "return": 0x28, "esc": 0x29, "escape": 0x29,
    "backspace": 0x2A, "tab": 0x2B, "space": 0x2C,
    "up": 0x52, "down": 0x51, "left": 0x50, "right": 0x4F,
    "home": 0x4A, "end": 0x4D, "pgup": 0x4B, "pgdn": 0x4E,
    "ins": 0x49, "del": 0x4C, "menu": 0x65, "capslock": 0x39,
    "printscreen": 0x46,
}
for _i in range(1, 13):
    KEY_USAGE["f%d" % _i] = 0x3A + _i - 1

MOD_BIT = {"ctrl": 1, "control": 1, "shift": 2, "alt": 4, "win": 8, "gui": 8, "meta": 8, "super": 8}

# 字符 -> (HID 键码, 是否要按 Shift)
CHAR_USAGE = {}
for _i, _c in enumerate("abcdefghijklmnopqrstuvwxyz"):
    CHAR_USAGE[_c] = (0x04 + _i, 0)
for _i, _c in enumerate("1234567890"):
    CHAR_USAGE[_c] = (0x1E + _i, 0)
CHAR_USAGE.update({
    " ": (0x2C, 0), "\n": (0x28, 0), "\t": (0x2B, 0),
    "-": (0x2D, 0), "=": (0x2E, 0), "[": (0x2F, 0), "]": (0x30, 0), "\\": (0x31, 0),
    ";": (0x33, 0), "'": (0x34, 0), "`": (0x35, 0), ",": (0x36, 0), ".": (0x37, 0), "/": (0x38, 0),
    "_": (0x2D, 1), "+": (0x2E, 1), "{": (0x2F, 1), "}": (0x30, 1), "|": (0x31, 1),
    ":": (0x33, 1), '"': (0x34, 1), "~": (0x35, 1), "<": (0x36, 1), ">": (0x37, 1), "?": (0x38, 1),
    "!": (0x1E, 1), "@": (0x1F, 1), "#": (0x20, 1), "$": (0x21, 1), "%": (0x22, 1),
    "^": (0x23, 1), "&": (0x24, 1), "*": (0x25, 1), "(": (0x26, 1), ")": (0x27, 1),
})
for _c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
    CHAR_USAGE[_c] = (CHAR_USAGE[_c.lower()][0], 1)


class EspError(Exception):
    pass


def resolve_key(name):
    """键名或单字符 -> (HID 键码, 是否需要 Shift)"""
    low = name.lower()
    if low in KEY_USAGE:
        return KEY_USAGE[low], 0
    if len(name) == 1 and name in CHAR_USAGE:
        return CHAR_USAGE[name]
    raise EspError("不认识的键: %r" % name)


def resolve_combo(spec):
    """ctrl+shift+v -> (修饰键位, HID 键码)"""
    mods = 0
    key = None
    for p in spec.lower().split("+"):
        if p in MOD_BIT:
            mods |= MOD_BIT[p]
        elif key is None:
            key = p
        else:
            raise EspError("组合键只能带一个普通键: %r" % spec)
    if key is None:
        raise EspError("组合键缺少普通键: %r" % spec)
    usage, shift = resolve_key(key)
    return mods | (2 if shift else 0), usage


def load_config():
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_config(cfg):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


class Board:
    """串口连接到的 ESP32, 一条指令一次往返"""

    def __init__(self, port=None, size=None):
        cfg = load_config()
        self.port = port or cfg.get("port", DEFAULT_PORT)
        self.size = size or tuple(cfg.get("size", DEFAULT_SIZE))
        self.version = None
        self.ser = serial.Serial(self.port, 115200, timeout=0.05, write_timeout=5)

    def close(self):
        self.ser.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def cmd(self, line, timeout=5.0):
        """发一行指令, 返回固件回复的第一行 (OK / ERR ... / PONG / STATUS ...)"""
        self.ser.reset_input_buffer()
        self.ser.write((line + "\n").encode("utf-8"))
        self.ser.flush()
        deadline = time.time() + timeout
        buf = b""
        while time.time() < deadline:
            # 先等 1 个字节, 再把已到达的一次读走: 回复只有几个字节, 按块读会每次等满超时
            buf += self.ser.read(1)
            if self.ser.in_waiting:
                buf += self.ser.read(self.ser.in_waiting)
            while b"\n" in buf:
                raw, buf = buf.split(b"\n", 1)
                reply = raw.decode("utf-8", "replace").strip()
                if reply.startswith(("OK", "ERR", "PONG", "STATUS", "READY", "USB_ON")):
                    return reply
        raise EspError("板子没有回应 (超时): %s" % line[:60])

    def run(self, line, timeout=5.0):
        reply = self.cmd(line, timeout)
        if reply.startswith("ERR"):
            raise EspError("固件拒绝 %r: %s" % (line[:60], reply))
        return reply

    def ping(self):
        return self.run("ping")

    def status(self):
        reply = self.cmd("status")
        self.version = 2 if " V=" in reply else 1
        return reply

    # ---- 键盘 ----
    def text(self, s):
        s = s.replace("\\n", "\n").replace("\r\n", "\n")
        bad = sorted(set(c for c in s if c not in CHAR_USAGE))
        if bad:
            print("提示: 这些字符键盘协议打不出来, 会被跳过: %s" % "".join(bad))
        out = []
        for ch in s:
            if ch == "\n":
                out.append("\\n")
            elif ch in CHAR_USAGE:
                out.append(ch)
        s = "".join(out)
        for i in range(0, len(s), 200):
            self.run("text " + s[i:i + 200], timeout=20)

    def key(self, name):
        usage, _shift = resolve_key(name)
        self.run("key %02x" % usage)

    def combo(self, spec):
        mods, usage = resolve_combo(spec)
        self.run("combo %x %02x" % (mods, usage))

    def hold(self, name, down):
        usage, _shift = resolve_key(name)
        self.run(("down " if down else "up ") + "%02x" % usage)

    def release_all(self):
        self.run("upall")

    # ---- 鼠标 ----
    def move(self, dx, dy):
        self.run("move %d %d" % (dx, dy))

    def click(self, button="left", times=1):
        self.run("click %s %d" % (button, times))

    def wheel(self, n):
        self.run("wheel %d" % n)

    def drag(self, dx, dy):
        self.run("drag %d %d" % (dx, dy))

    # ---- 绝对定位 (像素坐标) ----
    # 实测这台手机不接受 USB 触摸屏报告 (报告送达但不出点击), 所以用相对鼠标来定位:
    # Android 给鼠标移动加指针加速, 但速度低于约 450px/s 时不加。先大幅负向移动把指针撞到
    # 左上角 (被钳在 0,0), 停 150ms 让速度估计清零, 再小步慢走到目标点。
    def mouse_goto(self, x, y):
        self.run("move -5000 -5000")
        time.sleep(0.15)
        left, up = max(int(x), 0), max(int(y), 0)
        while left > 0 or up > 0:
            dx, dy = min(MOUSE_STEP, left), min(MOUSE_STEP, up)
            self.run("move %d %d" % (dx, dy))
            left, up = left - dx, up - dy
            if MOUSE_PAUSE:
                time.sleep(MOUSE_PAUSE)

    def tap(self, x, y):
        self.mouse_goto(x, y)
        self.click("left")

    def swipe(self, x1, y1, x2, y2, ms=300):
        self.mouse_goto(x1, y1)
        self.run("mdown left")
        time.sleep(0.05)
        dx, dy = x2 - x1, y2 - y1
        n = max(max(abs(dx), abs(dy)) // MOUSE_STEP, 1)
        for i in range(1, n + 1):
            px = round(dx * (i - 1) / n)
            py = round(dy * (i - 1) / n)
            self.run("move %d %d" % (round(dx * i / n) - px, round(dy * i / n) - py))
        time.sleep(0.05)
        self.run("mup")

    def scroll(self, direction, px=700):
        w, h = self.size
        if direction == "down":  # 手指上滑, 看下面的内容
            self.swipe(w // 2, int(h * 0.70), w // 2, int(h * 0.70) - px)
        else:
            self.swipe(w // 2, int(h * 0.28), w // 2, int(h * 0.28) + px)

    # ---- 原始触摸屏 (固件支持, 但实测手机不接受, 留作以后换描述符时用) ----
    def ttap(self, x, y):
        tx, ty = self.to_touch(x, y)
        print(self.run("tap %d %d" % (tx, ty)))

    def tswipe(self, x1, y1, x2, y2, ms=300):
        tx1, ty1 = self.to_touch(x1, y1)
        tx2, ty2 = self.to_touch(x2, y2)
        print(self.run("swipe %d %d %d %d %d" % (tx1, ty1, tx2, ty2, ms), timeout=10))


def fmt_status(reply):
    if reply.startswith("USB_ON"):  # v1 固件
        return "固件 v1 | %s | 蓝牙: %s" % (reply.split()[0], "已连接" if reply.rstrip().endswith("1") else "未连接")
    kv = dict(p.split("=", 1) for p in reply.split()[1:] if "=" in p)
    out = "固件 v%s | USB(手机线): %s | 蓝牙: %s | 触摸: %s" % (
        kv.get("V", "?"),
        "已连接" if kv.get("USB") == "1" else "未连接",
        "已连接" if kv.get("BLE") == "1" else "未连接",
        "支持" if kv.get("TOUCH") == "1" else "无",
    )
    if "INIT" in kv:  # USB 诊断: 协议栈是否启动 / 是否检测到主机
        out += " | USB 协议栈: %s, 主机: %s" % (
            "已启动" if kv.get("INIT") == "1" else "未启动",
            "已检测到" if kv.get("CONN") == "1" else "未检测到",
        )
    return out


def dispatch(board, name, a):
    """执行一条指令; 失败抛 EspError"""
    if name == "ping":
        print(board.ping())
    elif name == "status":
        print(fmt_status(board.status()))
    elif name == "text":
        board.text(" ".join(a))
        print("OK 已发送")
    elif name == "typefile":
        with open(a[0], "r", encoding="utf-8") as f:
            board.text(f.read())
        print("OK 已发送")
    elif name == "key":
        board.key(a[0])
        print("OK")
    elif name == "down":
        board.hold(a[0], True)
        print("OK")
    elif name == "up":
        board.hold(a[0], False)
        print("OK")
    elif name == "upall":
        board.release_all()
        print("OK")
    elif name == "combo":
        board.combo("+".join(a))
        print("OK")
    elif name == "move":
        board.move(int(a[0]), int(a[1]))
        print("OK")
    elif name == "click":
        board.click(a[0] if a else "left", int(a[1]) if len(a) > 1 else 1)
        print("OK")
    elif name == "wheel":
        board.wheel(int(a[0]))
        print("OK")
    elif name == "drag":
        board.drag(int(a[0]), int(a[1]))
        print("OK")
    elif name == "tap":
        board.tap(int(a[0]), int(a[1]))
        print("OK")
    elif name == "ttap":
        board.ttap(int(a[0]), int(a[1]))
        print("OK")
    elif name == "tswipe":
        board.tswipe(*[int(x) for x in a[:4]])
        print("OK")
    elif name == "swipe":
        board.swipe(int(a[0]), int(a[1]), int(a[2]), int(a[3]), int(a[4]) if len(a) > 4 else 300)
        print("OK")
    elif name == "scroll":
        board.scroll(a[0].lower(), int(a[1]) if len(a) > 1 else 700)
        print("OK")
    elif name == "size":
        cfg = load_config()
        cfg["size"] = [int(a[0]), int(a[1])]
        save_config(cfg)
        print("已保存屏幕分辨率 %sx%s" % (a[0], a[1]))
    elif name == "port":
        cfg = load_config()
        cfg["port"] = a[0]
        save_config(cfg)
        print("已保存串口 %s" % a[0])
    elif name == "raw":
        print(board.run(" ".join(a)))
    elif name == "live":
        live(board)
    elif name in NEED_V2:  # home back volup ... led: 参数原样转给固件
        board.run(" ".join([name] + a))
        print("OK")
    else:
        raise EspError("不认识的指令: %s (用 --help 查看用法)" % name)


def read_line_console():
    """用 msvcrt 逐个字符读一行并回显 (交互模式里输入 /指令 用)"""
    import msvcrt
    line = ""
    while True:
        ch = msvcrt.getwch()
        if ch in ("\r", "\n"):
            print()
            return line
        if ch == "\x03":
            return "/quit"
        if ch == "\x08":
            if line:
                line = line[:-1]
                sys.stdout.write("\b \b")
        elif ord(ch) >= 32:
            line += ch
            sys.stdout.write(ch)
        sys.stdout.flush()


def live(board):
    """交互模式: 窗口里敲的键直接发到手机"""
    try:
        import msvcrt
    except ImportError:
        raise EspError("交互模式目前只支持 Windows")
    print("交互模式: 敲键盘直接发到手机, 输入 /指令 执行其他操作, /quit 退出")
    print("  Esc=返回  F1=Home  F2=返回  F3=菜单  F10=音量-  F11=音量+  F12=静音")
    print("  方向键/回车/退格/Tab/Home/End/PgUp/PgDn 原样发送, Ctrl+字母 / Alt+字母 发组合键")
    print("  /tap x y   /swipe x1 y1 x2 y2   /scroll up|down   /move dx dy   /click [left|right]")
    print("  /wheel n   /drag dx dy   /text 内容   /home /back /volup ...   /status   /help")
    pending = ""
    warned = False
    ext_keys = {"H": "up", "P": "down", "K": "left", "M": "right",
                "G": "home", "O": "end", "I": "pgup", "Q": "pgdn", "R": "ins", "S": "del"}
    while True:
        if not msvcrt.kbhit():
            if pending:
                board.text(pending)
                pending = ""
            time.sleep(0.015)
            continue
        ch = msvcrt.getwch()
        try:
            if ord(ch) >= 32 and ch in CHAR_USAGE:  # 可打印字符先攒着, 连续的一起发
                pending += ch
                continue
            if pending:
                board.text(pending)
                pending = ""
            if ch == "\x03":  # Ctrl+C
                return
            if ch in ("\x00", "\xe0"):  # 功能键 / Alt 组合
                ext = msvcrt.getwch()
                if ch == "\x00" and "\x3b" <= ext <= "\x44":  # F1..F10
                    n = ord(ext) - 0x3B + 1
                    special = {1: "home", 2: "back", 3: "menu", 10: "voldown"}
                    if n in special:
                        board.run(special[n])
                    else:
                        board.key("f%d" % n)
                elif ext == "\x85":  # F11
                    board.run("volup")
                elif ext == "\x86":  # F12
                    board.run("mute")
                elif ext in ext_keys:
                    board.key(ext_keys[ext])
                elif ch == "\x00" and "a" <= ext.lower() <= "z":  # Alt+字母
                    board.combo("alt+" + ext.lower())
                continue
            if ch == "/":
                sys.stdout.write("/")
                sys.stdout.flush()
                line = read_line_console()
                if not do_live_command(board, line):
                    return
                continue
            if ch == "\x1b":
                board.run("back")
            elif ch == "\r" or ch == "\n":
                board.key("enter")
            elif ch == "\x08":
                board.key("backspace")
            elif ch == "\t":
                board.key("tab")
            elif "\x01" <= ch <= "\x1a":  # Ctrl+字母 (h/j/m 已被退格/回车占用)
                c = chr(ord("a") + ord(ch) - 1)
                if c not in ("h", "j", "m"):
                    board.combo("ctrl+" + c)
            elif ord(ch) >= 32 and not warned:  # 中文等无法通过键盘协议输入
                print("\n提示: 中文等字符无法通过键盘协议输入, 只支持英文数字符号")
                warned = True
        except EspError as e:
            print("\n失败: %s" % e)


def do_live_command(board, line):
    """执行交互模式里的一行指令, 返回 False 表示退出"""
    parts = line.strip().split()
    if not parts:
        return True
    name = parts[0].lower()
    if name in ("quit", "exit", "q"):
        return False
    if name in ("help", "?"):
        print(__doc__)
        return True
    if name == "live":
        return True
    try:
        dispatch(board, name, parts[1:])
    except (EspError, IndexError, ValueError) as e:
        print("失败: %s" % ("" if isinstance(e, (IndexError, ValueError)) else e) + " (参数不对, 输入 /help 看用法)")
    return True


def main(argv):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    port, size, rest = None, None, []
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg in ("-h", "--help"):
            print(__doc__)
            return 0
        if arg == "--port" and i + 1 < len(argv):
            port = argv[i + 1]
            i += 2
            continue
        if arg == "--size" and i + 1 < len(argv):
            size = tuple(int(x) for x in argv[i + 1].lower().split("x"))
            i += 2
            continue
        rest.append(arg)
        i += 1
    if not rest:
        print(__doc__)
        return 2
    name, a = rest[0].lower(), rest[1:]
    try:
        board = Board(port, size)
    except serial.SerialException as e:
        print("打不开串口: %s\n用 --port 指定, 或执行 `espctl port COMx` 保存" % e)
        return 1
    with board:
        try:
            dispatch(board, name, a)
        except EspError as e:
            if name in NEED_V2 and board.version != 2:
                try:
                    board.status()
                except EspError:
                    pass
                if board.version == 1:
                    print("当前板子还是 v1 固件, 指令 %r 需要 v2 (usb_hid_kb/usb_hid_kb.ino)" % name)
                    return 1
            print("失败: %s" % e)
            return 1
        except (IndexError, ValueError):
            print("参数不对, 用 --help 查看用法")
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
