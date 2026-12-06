"""ESP32-S3 BLE HID 键盘

配对后可在 REPL 中调用:
    import ble_hid_keyboard as k
    k.kb.text("hello")
    k.kb.tap(k.KEY_ENTER)
"""

import bluetooth
import json
import time

_IRQ_CENTRAL_CONNECT = 1
_IRQ_CENTRAL_DISCONNECT = 2
_IRQ_GATTS_WRITE = 3
_IRQ_GET_SECRET = 29
_IRQ_SET_SECRET = 30

_SECRET_FILE = "ble_secrets.json"

U = bluetooth.UUID
FLAG_READ = bluetooth.FLAG_READ
FLAG_WRITE_NR = bluetooth.FLAG_WRITE_NO_RESPONSE
FLAG_NOTIFY = bluetooth.FLAG_NOTIFY

# 修饰键
CTRL = 0x01
SHIFT = 0x02
ALT = 0x04
GUI = 0x08

# 常用按键
KEY_ENTER = 0x28
KEY_ESC = 0x29
KEY_BACKSPACE = 0x2A
KEY_TAB = 0x2B
KEY_SPACE = 0x2C
KEY_LEFT = 0x50
KEY_RIGHT = 0x4F
KEY_UP = 0x52
KEY_DOWN = 0x51

_REPORT_MAP = bytes((
    0x05, 0x01, 0x09, 0x06, 0xA1, 0x01,
    0x05, 0x07, 0x19, 0xE0, 0x29, 0xE7, 0x15, 0x00, 0x25, 0x01,
    0x75, 0x01, 0x95, 0x08, 0x81, 0x02,
    0x95, 0x01, 0x75, 0x08, 0x81, 0x01,
    0x95, 0x05, 0x75, 0x01, 0x05, 0x08, 0x19, 0x01, 0x29, 0x05, 0x91, 0x02,
    0x95, 0x01, 0x75, 0x03, 0x91, 0x01,
    0x95, 0x06, 0x75, 0x08, 0x15, 0x00, 0x25, 0x65, 0x05, 0x07,
    0x19, 0x00, 0x29, 0x65, 0x81, 0x00,
    0xC0,
))

_HID_SERVICE = (
    U(0x1812),
    (
        (U(0x2A4A), FLAG_READ),
        (U(0x2A4B), FLAG_READ),
        (U(0x2A4C), FLAG_WRITE_NR),
        (U(0x2A4E), FLAG_READ | FLAG_WRITE_NR),
        (U(0x2A4D), FLAG_READ | FLAG_NOTIFY, ((U(0x2908), FLAG_READ),)),
    ),
)

# Device Information Service: PnP ID (手机 HID 主机必需)
_DIS_SERVICE = (
    U(0x180A),
    (
        (U(0x2A50), FLAG_READ),
    ),
)

# Battery Service: Battery Level
_BATT_SERVICE = (
    U(0x180F),
    (
        (U(0x2A19), FLAG_READ),
    ),
)

# PnP ID: USB vendor source, VID 0x2EA1, PID 0x2B10, version 1.0
_PNP_ID = bytes((0x02, 0xE1, 0x2E, 0x10, 0x2B, 0x01, 0x00))

_ADV_DATA = bytes((2, 0x01, 0x06, 3, 0x03, 0x12, 0x18, 3, 0x19, 0xC1, 0x03))
_NAME = b"ESP32-S3 KB"

_CHARS = {
    "a": (0x04, 0), "b": (0x05, 0), "c": (0x06, 0), "d": (0x07, 0),
    "e": (0x08, 0), "f": (0x09, 0), "g": (0x0A, 0), "h": (0x0B, 0),
    "i": (0x0C, 0), "j": (0x0D, 0), "k": (0x0E, 0), "l": (0x0F, 0),
    "m": (0x10, 0), "n": (0x11, 0), "o": (0x12, 0), "p": (0x13, 0),
    "q": (0x14, 0), "r": (0x15, 0), "s": (0x16, 0), "t": (0x17, 0),
    "u": (0x18, 0), "v": (0x19, 0), "w": (0x1A, 0), "x": (0x1B, 0),
    "y": (0x1C, 0), "z": (0x1D, 0),
    "1": (0x1E, 0), "2": (0x1F, 0), "3": (0x20, 0), "4": (0x21, 0),
    "5": (0x22, 0), "6": (0x23, 0), "7": (0x24, 0), "8": (0x25, 0),
    "9": (0x26, 0), "0": (0x27, 0),
    " ": (0x2C, 0), "\n": (0x28, 0), "\t": (0x2B, 0),
    "-": (0x2D, 0), "=": (0x2E, 0), "[": (0x2F, 0), "]": (0x30, 0),
    "\\": (0x31, 0), ";": (0x33, 0), "'": (0x34, 0), "`": (0x35, 0),
    ",": (0x36, 0), ".": (0x37, 0), "/": (0x38, 0),
    "_": (0x2D, SHIFT), "+": (0x2E, SHIFT), "{": (0x2F, SHIFT), "}": (0x30, SHIFT),
    "|": (0x31, SHIFT), ":": (0x33, SHIFT), '"': (0x34, SHIFT), "~": (0x35, SHIFT),
    "<": (0x36, SHIFT), ">": (0x37, SHIFT), "?": (0x38, SHIFT),
    "!": (0x1E, SHIFT), "@": (0x1F, SHIFT), "#": (0x20, SHIFT), "$": (0x21, SHIFT),
    "%": (0x22, SHIFT), "^": (0x23, SHIFT), "&": (0x24, SHIFT), "*": (0x25, SHIFT),
    "(": (0x26, SHIFT), ")": (0x27, SHIFT),
}


class Keyboard:
    def __init__(self):
        self.conn = None
        self.log = []
        self.secrets = {}
        self._load_secrets()
        self.ble = bluetooth.BLE()
        self.ble.active(True)
        self.ble.config(bond=True, io=3, le_secure=True, mitm=False)
        self.ble.irq(self._irq)
        handles = self.ble.gatts_register_services((_HID_SERVICE, _DIS_SERVICE, _BATT_SERVICE))
        h = handles[0]
        self.h_info, self.h_map, self.h_ctrl, self.h_proto, self.h_report = h[:5]
        self.h_pnp = handles[1][0]
        self.h_batt = handles[2][0]
        self.ble.gatts_write(self.h_info, bytes((0x11, 0x01, 0x00, 0x02)), False)
        self.ble.gatts_set_buffer(self.h_map, len(_REPORT_MAP), False)
        self.ble.gatts_write(self.h_map, _REPORT_MAP, False)
        self.ble.gatts_write(self.h_ctrl, b"\x00", False)
        self.ble.gatts_write(self.h_proto, b"\x01", False)
        self.ble.gatts_set_buffer(self.h_report, 8, False)
        self.ble.gatts_write(self.h_report, bytes(8), False)
        try:
            # 报告参考描述符(0x2908): 报告ID 0, 输入报告
            self.ble.gatts_write(self.h_report + 2, b"\x00\x01", False)
        except OSError:
            pass
        # PnP ID 和电池电量
        self.ble.gatts_write(self.h_pnp, _PNP_ID, False)
        self.ble.gatts_write(self.h_batt, bytes((100,)), False)
        self._advertise()

    def _advertise(self):
        scan = bytes((len(_NAME) + 1, 0x09)) + _NAME
        self.ble.gap_advertise(200000, adv_data=_ADV_DATA, resp_data=scan)

    def _load_secrets(self):
        try:
            with open(_SECRET_FILE) as f:
                for st, k, v in json.load(f):
                    self.secrets[(st, bytes(k))] = bytes(v)
        except (OSError, ValueError):
            pass

    def _save_secrets(self):
        try:
            with open(_SECRET_FILE, "w") as f:
                json.dump([[st, list(k), list(v)] for (st, k), v in self.secrets.items()], f)
        except OSError:
            pass

    def _irq(self, event, data):
        self.log.append(event)
        if len(self.log) > 20:
            del self.log[0]
        if event == _IRQ_CENTRAL_CONNECT:
            self.conn = data[0]
        elif event == _IRQ_CENTRAL_DISCONNECT:
            self.conn = None
            self._advertise()
        elif event == _IRQ_GATTS_WRITE:
            pass
        elif event == _IRQ_GET_SECRET:
            sec_type, index, key = data
            if key is None:
                items = [v for (st, _), v in self.secrets.items() if st == sec_type]
                if index < len(items):
                    return items[index]
                return None
            return self.secrets.get((sec_type, bytes(key)))
        elif event == _IRQ_SET_SECRET:
            sec_type, key, value = data
            k = (sec_type, bytes(key))
            if value is None:
                self.secrets.pop(k, None)
            else:
                self.secrets[k] = bytes(value)
            self._save_secrets()
            return True

    def _send(self, report):
        if self.conn is not None:
            try:
                self.ble.gatts_notify(self.conn, self.h_report, report)
            except OSError:
                pass

    def press(self, key, mod=0):
        self._send(bytes((mod, 0, key, 0, 0, 0, 0, 0)))

    def release(self):
        self._send(bytes(8))

    def tap(self, key, mod=0, hold=0.02):
        self.press(key, mod)
        time.sleep(hold)
        self.release()
        time.sleep(0.01)

    def text(self, s):
        for ch in s:
            code = _CHARS.get(ch)
            if code is None:
                code = _CHARS.get(ch.lower())
                if code is not None and ch.isupper():
                    code = (code[0], code[1] | SHIFT)
            if code:
                self.tap(code[0], code[1])
            time.sleep(0.01)


kb = Keyboard()
