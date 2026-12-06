"""扫描编译出的固件, 检查里面的 HID 报告描述符.

不手抄描述符: 直接在 build/usb_hid_kb/usb_hid_kb.ino.bin 里找 HID 报告描述符
(都以 Usage Page / Usage / Collection(Application) / Report ID 开头), 按规范解析每个
顶层集合, 再核对:
  - USB 侧: 键盘(1) / 鼠标(2) / 系统键(4) / 触摸屏(7) 各一个, 报告 ID 不重复
  - BLE 侧: 键盘(1) / 鼠标(2) / 系统键(4) 三个集合连续存放
  - 每个报告的数据对齐到整字节, 长度等于固件实际发送的字节数
  - 触摸屏 X/Y 逻辑范围是 0..32767

描述符里的位数不含报告 ID 字节; TinyUSB 发送时自动加 ID, 所以固件里
"uint8_t r[N] = {ID, ...}" 的 N 应等于描述符字节数 + 1.

用法: py tools/check_hid_desc.py [固件.bin]
"""
import io
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
DEFAULT_BIN = os.path.join(ROOT, "build", "usb_hid_kb", "usb_hid_kb.ino.bin")
INO = os.path.join(ROOT, "usb_hid_kb", "usb_hid_kb.ino")

GLOBAL_NAMES = {0x0: "page", 0x1: "lmin", 0x2: "lmax", 0x7: "size", 0x8: "id", 0x9: "count"}
MAIN_KIND = {0x8: "in", 0x9: "out", 0xB: "feat"}
KIND_CN = {"in": "输入", "out": "输出", "feat": "特性"}
USAGES = {(0x01, 0x06): "键盘", (0x01, 0x02): "鼠标", (0x0C, 0x01): "系统键", (0x0D, 0x04): "触摸屏"}

# (报告 ID, 输入字节数, 输出字节数)
EXPECT_USB = {"键盘": (1, 8, 1), "鼠标": (2, 5, 0), "系统键": (4, 2, 0), "触摸屏": (7, 6, 0)}
EXPECT_BLE = {"键盘": (1, 8, 1), "鼠标": (2, 4, 0), "系统键": (4, 2, 0)}
# 固件自己拼的四个报告 -> (正则, 数组里是否含报告 ID 字节).
# BLE 的三个数组自带 ID; 触摸屏走 USBHID::SendReport(id, ...), ID 由库自动加, 数组里没有
SEND_PATTERNS = {
    "键盘": (r"uint8_t r\[(\d+)\] = \{0x01, kbMods", True),
    "鼠标": (r"uint8_t r\[(\d+)\] = \{0x02, mouseBtn", True),
    "系统键": (r"uint8_t r\[(\d+)\] = \{0x04, \(uint8_t\)usage", True),
    "触摸屏": (r"uint8_t r\[(\d+)\] = \{\(uint8_t\)\(tip", False),
}


def parse_collection(data, start):
    """从 start 解析一个顶层集合, 返回 (结束偏移, 集合信息); 结构不对返回 (None, 错误)"""
    g = {"page": 0, "lmin": 0, "lmax": 0, "size": 0, "count": 0, "id": 0}
    stack = []
    usages = []
    depth = 0
    app = None
    i = start
    while i < len(data):
        b = data[i]
        i += 1
        if b == 0xFE:
            return None, "偏移 %d: 出现长格式项" % (i - 1)
        size, typ, tag = b & 3, (b >> 2) & 3, b >> 4
        if size == 3:
            size = 4
        if i + size > len(data):
            return None, "偏移 %d: 数据被截断" % (i - 1)
        val = int.from_bytes(data[i:i + size], "little")
        i += size
        if typ == 1:    # Global
            if tag == 0xA:
                stack.append(dict(g))
            elif tag == 0xB:
                if not stack:
                    return None, "偏移 %d: POP 没有对应的 PUSH" % (i - 1)
                g = stack.pop()
            elif tag in GLOBAL_NAMES:
                g[GLOBAL_NAMES[tag]] = val
        elif typ == 2:  # Local
            if tag == 0:
                usages.append(val)
        elif typ == 0:  # Main
            if tag == 0xA:      # Collection
                if depth == 0:
                    app = {"offset": start, "page": g["page"], "usage": usages[0] if usages else 0,
                           "type": val, "bits": {}, "inputs": []}
                depth += 1
            elif tag == 0xC:    # End Collection
                depth -= 1
                if depth == 0:
                    return i, app
                if depth < 0:
                    return None, "偏移 %d: END_COLLECTION 多了一个" % (i - 1)
            elif tag in MAIN_KIND:
                if app is None:
                    return None, "偏移 %d: 集合外出现输入/输出项" % (i - 1)
                kind = MAIN_KIND[tag]
                bits = g["size"] * g["count"]
                app["bits"][(g["id"], kind)] = app["bits"].get((g["id"], kind), 0) + bits
                if kind == "in":
                    app["inputs"].append((g["size"], g["count"], g["lmin"], g["lmax"]))
            usages = []
        else:
            return None, "偏移 %d: 保留的类型 3" % (i - 1)
    return None, "偏移 %d: 集合没有结束" % start


def find_collections(data):
    """在全镜像里找所有顶层 HID 集合 (签名: 05 页 09 用法 A1 01 85 ID)"""
    found = []
    errors = []
    for i in range(len(data) - 8):
        if (data[i] == 0x05 and data[i + 2] == 0x09 and data[i + 4] == 0xA1 and data[i + 5] == 0x01
                and data[i + 6] == 0x85 and (data[i + 1], data[i + 3]) in USAGES):
            end, app = parse_collection(data, i)
            if end is None:
                errors.append(app)
            else:
                found.append(app)
    return found, errors


def name_of(app):
    return USAGES.get((app["page"], app["usage"]), "页 0x%02X 用法 0x%02X" % (app["page"], app["usage"]))


def describe(app):
    parts = ["ID %d %s %d bit" % (rid, KIND_CN[kind], bits) for (rid, kind), bits in sorted(app["bits"].items())]
    if any(bits % 8 for bits in app["bits"].values()):
        parts.append("<-- 没对齐到字节!")
    return ", ".join(parts)


def want_bits(spec):
    """(ID, 输入字节, 输出字节) -> 描述符里应有的 {(ID, 方向): 位数}"""
    rid, in_bytes, out_bytes = spec
    want = {(rid, "in"): in_bytes * 8}
    if out_bytes:
        want[(rid, "out")] = out_bytes * 8
    return want


def firmware_send_bytes():
    """从 .ino 读出固件自己拼的报告数据字节数 (数组长度去掉报告 ID 那一字节)"""
    src = io.open(INO, encoding="utf-8").read()
    return {name: int(re.search(pat, src).group(1)) - (1 if has_id else 0)
            for name, (pat, has_id) in SEND_PATTERNS.items()}


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_BIN
    data = open(path, "rb").read()
    print("固件: %s (%d 字节)" % (os.path.relpath(path, ROOT), len(data)))
    found, errors = find_collections(data)
    print("找到 %d 个顶层 HID 集合:" % len(found))
    for app in found:
        print("   偏移 0x%06X  %s  %s" % (app["offset"], name_of(app), describe(app)))

    problems = list(errors)
    of = lambda key: [a for a in found if name_of(a) == key]  # noqa: E731
    kbd, mouse, cc, touch = of("键盘"), of("鼠标"), of("系统键"), of("触摸屏")

    # BLE: 键盘 + 鼠标 + 系统键 三个集合在镜像里连续存放
    end_of = lambda app: parse_collection(data, app["offset"])[0]  # noqa: E731
    ble = None
    for m in mouse:
        for k in kbd:
            for c in cc:
                if k["offset"] < m["offset"] < c["offset"] and end_of(k) == m["offset"] and end_of(m) == c["offset"]:
                    ble = {"键盘": [k], "鼠标": [m], "系统键": [c]}
    if ble is None:
        problems.append("没找到连续存放的 BLE 描述符 (键盘 + 鼠标 + 系统键)")

    # USB: 剩下的键盘 / 鼠标 / 系统键 加上触摸屏
    usb = {name: [a for a in group if ble is None or a not in ble.get(name, [])]
           for name, group in (("键盘", kbd), ("鼠标", mouse), ("系统键", cc), ("触摸屏", touch))}

    send = firmware_send_bytes()
    for side, table in (("USB", usb), ("BLE", ble)):
        if table is None:
            continue
        for name, spec in (EXPECT_USB if side == "USB" else EXPECT_BLE).items():
            apps = table[name]
            if len(apps) != 1:
                problems.append("%s %s描述符应该恰好 1 个, 实际 %d 个" % (side, name, len(apps)))
                continue
            if apps[0]["bits"] != want_bits(spec):
                problems.append("%s %s报告表不对: 实际 %s, 预期 %s" % (
                    side, name, sorted(apps[0]["bits"].items()), sorted(want_bits(spec).items())))
            if side == "BLE" and send[name] != spec[1]:
                problems.append("BLE %s: 描述符 %d 字节, 固件发送 %d 字节" % (name, spec[1], send[name]))
            if side == "USB" and name == "触摸屏" and send[name] != spec[1]:
                problems.append("触摸屏: 描述符 %d 字节, 固件发送 %d 字节" % (spec[1], send[name]))
            if any(bits % 8 for bits in apps[0]["bits"].values()):
                problems.append("%s %s有报告没对齐到字节" % (side, name))

    ids = [(spec[0], name) for name, spec in EXPECT_USB.items() for _ in usb[name]]
    for rid in {r for r, _ in ids}:
        owners = sorted({n for r, n in ids if r == rid})
        if len(owners) > 1:
            problems.append("USB 报告 ID %d 被 %s 共用" % (rid, " 和 ".join(owners)))

    for app in touch:
        xy = [inp for inp in app["inputs"] if inp[0] == 16]
        if len(xy) != 1 or xy[0][1] != 2 or xy[0][2] != 0 or xy[0][3] != 32767:
            problems.append("触摸屏 X/Y 应为两个 16 位输入且逻辑范围 0..32767: %s" % (app["inputs"],))

    for p in problems:
        print("<-- %s" % p)
    if not problems:
        print("USB: 键盘 ID1 / 鼠标 ID2 / 系统键 ID4 / 触摸屏 ID7, 互不冲突")
        print("固件发送的数据长度: %s, 都和描述符一致" % send)
    print("检查结果: %s" % ("通过" if not problems else "有问题"))
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
