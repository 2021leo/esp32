#include "USB.h"
#include "esp32-hal-tinyusb.h"  // tud_mounted()
#include "USBHIDKeyboard.h"
#include "USBHIDMouse.h"
#include "USBHIDConsumerControl.h"
#include <NimBLEDevice.h>
#include <NimBLEHIDDevice.h>
#include <NimBLEServer.h>

// ESP32-S3 双通道 HID 固件 v2
// - USB/OTG 口: 键盘 + 鼠标 + 系统键 + 绝对触摸屏 (TinyUSB, 同一个 HID 接口)
//   报告 ID: 1=键盘 2=鼠标 4=系统键(库固定) 7=触摸
// - BLE: 蓝牙键盘 + 鼠标 + 系统键 "ESP32-S3 KB" (NimBLE, 报告 ID 1/2/4, 无触摸)
// - COM 口 (UART0/CH343): 指令通道 115200, 一行一条指令, 以 \n 结尾, 每条回一行
// - 板载 WS2812 (GPIO48): 飞机防撞灯三闪
//
// 指令                                 回复
//   ping                               PONG
//   status                             STATUS V=2 USB=0|1 BLE=0|1 TOUCH=1 INIT=0|1 CONN=0|1
//                                      USB=手机已完成枚举, INIT=USB 协议栈已启动, CONN=检测到主机
//   usbrd                              软断开再连接, 让手机重新枚举
//   rep <id hex> <字节 hex>...          调试: 原样发一个报告, 回 OK TX=0|1 (是否被手机取走)
//   text <内容>                         打字, 仅 ASCII, \n 表示换行
//   key <名称|hex>                      单键, 自动松开
//   combo <mod> <键>                    组合键, mod 位: 1=CTRL 2=SHIFT 4=ALT 8=GUI
//   down <键> / up <键> / upall         按住 / 松开 / 全部松开
//   home back menu search               系统键 (Consumer 页)
//   volup voldown mute
//   play next prev stop
//   wakeup sleep power
//   consumer <hex>                      其他 Consumer 页按键, 如 192 计算器
//   move <dx> <dy>                      鼠标相对移动
//   wheel <n>                           滚轮, 正=向上翻, 负=向下翻
//   click [left|right|middle] [次数]     鼠标单击/连击
//   mdown <键> / mup [键]                鼠标按住 / 松开
//   drag <dx> <dy>                      按住左键移动
//   tap <x> <y>                         触摸点按, 坐标 0..32767
//   swipe <x1> <y1> <x2> <y2> [毫秒]     触摸滑动
//   tdown <x> <y> / tmove <x> <y> / tup 触摸按下 / 移动 / 抬起
//   led on|off                          飞机灯
// 其余指令                              ERR unknown

#define FW_VERSION 2
#define TOUCH_REPORT_ID 0x07
#define TOUCH_MAX 32767

// ---------------- USB 绝对触摸屏 ----------------
// 报告 (6 字节): [TipSwitch|InRange|填充] [X低] [X高] [Y低] [Y高] [ContactCount]
// X/Y 逻辑范围 0..32767, 手机把它映射到整块屏幕
static const uint8_t TOUCH_REPORT_DESC[] = {
    0x05, 0x0D,             // Usage Page (Digitizers)
    0x09, 0x04,             // Usage (Touch Screen)
    0xA1, 0x01,             // Collection (Application)
    0x85, TOUCH_REPORT_ID,  //   Report ID (7)
    0x09, 0x22,             //   Usage (Finger)
    0xA1, 0x02,             //   Collection (Logical)
    0x09, 0x42,             //     Usage (Tip Switch)
    0x15, 0x00,             //     Logical Minimum (0)
    0x25, 0x01,             //     Logical Maximum (1)
    0x75, 0x01,             //     Report Size (1)
    0x95, 0x01,             //     Report Count (1)
    0x81, 0x02,             //     Input (Data, Variable, Absolute)
    0x09, 0x32,             //     Usage (In Range)
    0x81, 0x02,             //     Input (Data, Variable, Absolute)
    0x95, 0x06,             //     Report Count (6)
    0x81, 0x03,             //     Input (Constant)
    0x05, 0x01,             //     Usage Page (Generic Desktop)
    0x09, 0x30,             //     Usage (X)
    0x09, 0x31,             //     Usage (Y)
    0x16, 0x00, 0x00,       //     Logical Minimum (0)
    0x26, 0xFF, 0x7F,       //     Logical Maximum (32767)
    0x75, 0x10,             //     Report Size (16)
    0x95, 0x02,             //     Report Count (2)
    0x81, 0x02,             //     Input (Data, Variable, Absolute)
    0xC0,                   //   End Collection
    0x05, 0x0D,             //   Usage Page (Digitizers)
    0x09, 0x54,             //   Usage (Contact Count)
    0x75, 0x08,             //   Report Size (8)
    0x95, 0x01,             //   Report Count (1)
    0x81, 0x02,             //   Input (Data, Variable, Absolute)
    0xC0,                   // End Collection
};

class USBHIDTouch : public USBHIDDevice {
public:
  USBHIDTouch() {
    static bool initialized = false;
    if (!initialized) {
      initialized = true;
      hid.addDevice(this, sizeof(TOUCH_REPORT_DESC));
    }
  }
  void begin() { hid.begin(); }
  bool send(uint8_t tip, uint16_t x, uint16_t y) {
    uint8_t r[6] = {(uint8_t)(tip ? 0x03 : 0x00), (uint8_t)x, (uint8_t)(x >> 8), (uint8_t)y, (uint8_t)(y >> 8), 1};
    return hid.SendReport(TOUCH_REPORT_ID, r, sizeof(r));
  }
  bool ready() { return hid.ready(); }  // HID 中断端点是否空闲
  // 调试用: 原样发一个带报告 ID 的报告, 返回手机是否取走
  bool sendRaw(uint8_t id, const uint8_t *data, size_t len) { return hid.SendReport(id, data, len); }
  uint16_t _onGetDescriptor(uint8_t *dst) override {
    memcpy(dst, TOUCH_REPORT_DESC, sizeof(TOUCH_REPORT_DESC));
    return sizeof(TOUCH_REPORT_DESC);
  }

private:
  USBHID hid;
};

// 声明顺序 = USB 报告描述符里的顺序: 键盘(1) 鼠标(2) 系统键(3) 触摸(4)
USBHIDKeyboard Keyboard;
USBHIDMouse Mouse;
USBHIDConsumerControl ConsumerControl;
USBHIDTouch Touch;
HardwareSerial Cmd(0);

// ---------------- BLE HID ----------------
// 报告 ID 和 USB 对应: 1=键盘, 2=鼠标, 4=Consumer 系统键
static const uint8_t BLE_REPORT_MAP[] = {
    0x05, 0x01,  // Usage Page (Generic Desktop)
    0x09, 0x06,  // Usage (Keyboard)
    0xA1, 0x01,  // Collection (Application)
    0x85, 0x01,  //   Report ID (1)
    0x05, 0x07,  //   Usage Page (Keyboard)
    0x19, 0xE0,  //   Usage Minimum (Left Control)
    0x29, 0xE7,  //   Usage Maximum (Right GUI)
    0x15, 0x00,  //   Logical Minimum (0)
    0x25, 0x01,  //   Logical Maximum (1)
    0x75, 0x01,  //   Report Size (1)
    0x95, 0x08,  //   Report Count (8)
    0x81, 0x02,  //   Input (Data, Variable, Absolute) - 修饰键
    0x95, 0x01,  //   Report Count (1)
    0x75, 0x08,  //   Report Size (8)
    0x81, 0x01,  //   Input (Constant) - 保留字节
    0x95, 0x05,  //   Report Count (5)
    0x75, 0x01,  //   Report Size (1)
    0x05, 0x08,  //   Usage Page (LEDs)
    0x19, 0x01,  //   Usage Minimum (1)
    0x29, 0x05,  //   Usage Maximum (5)
    0x91, 0x02,  //   Output (Data, Variable, Absolute) - LED
    0x95, 0x01,  //   Report Count (1)
    0x75, 0x03,  //   Report Size (3)
    0x91, 0x01,  //   Output (Constant) - LED 填充
    0x95, 0x06,  //   Report Count (6)
    0x75, 0x08,  //   Report Size (8)
    0x15, 0x00,  //   Logical Minimum (0)
    0x25, 0x65,  //   Logical Maximum (101)
    0x05, 0x07,  //   Usage Page (Keyboard)
    0x19, 0x00,  //   Usage Minimum (0)
    0x29, 0x65,  //   Usage Maximum (101)
    0x81, 0x00,  //   Input (Data, Array)
    0xC0,        // End Collection

    0x05, 0x01,  // Usage Page (Generic Desktop)
    0x09, 0x02,  // Usage (Mouse)
    0xA1, 0x01,  // Collection (Application)
    0x85, 0x02,  //   Report ID (2)
    0x09, 0x01,  //   Usage (Pointer)
    0xA1, 0x00,  //   Collection (Physical)
    0x05, 0x09,  //     Usage Page (Buttons)
    0x19, 0x01,  //     Usage Minimum (1)
    0x29, 0x03,  //     Usage Maximum (3)
    0x15, 0x00,  //     Logical Minimum (0)
    0x25, 0x01,  //     Logical Maximum (1)
    0x95, 0x03,  //     Report Count (3)
    0x75, 0x01,  //     Report Size (1)
    0x81, 0x02,  //     Input (Data, Variable, Absolute)
    0x95, 0x01,  //     Report Count (1)
    0x75, 0x05,  //     Report Size (5)
    0x81, 0x03,  //     Input (Constant)
    0x05, 0x01,  //     Usage Page (Generic Desktop)
    0x09, 0x30,  //     Usage (X)
    0x09, 0x31,  //     Usage (Y)
    0x09, 0x38,  //     Usage (Wheel)
    0x15, 0x81,  //     Logical Minimum (-127)
    0x25, 0x7F,  //     Logical Maximum (127)
    0x75, 0x08,  //     Report Size (8)
    0x95, 0x03,  //     Report Count (3)
    0x81, 0x06,  //     Input (Data, Variable, Relative)
    0xC0,        //   End Collection
    0xC0,        // End Collection

    0x05, 0x0C,        // Usage Page (Consumer)
    0x09, 0x01,        // Usage (Consumer Control)
    0xA1, 0x01,        // Collection (Application)
    0x85, 0x04,        //   Report ID (4)
    0x15, 0x00,        //   Logical Minimum (0)
    0x26, 0xFF, 0x03,  //   Logical Maximum (1023)
    0x19, 0x00,        //   Usage Minimum (0)
    0x2A, 0xFF, 0x03,  //   Usage Maximum (1023)
    0x75, 0x10,        //   Report Size (16)
    0x95, 0x01,        //   Report Count (1)
    0x81, 0x00,        //   Input (Data, Array, Absolute)
    0xC0,              // End Collection
};

static NimBLEHIDDevice *bleHid = nullptr;
static NimBLECharacteristic *bleKbIn = nullptr;
static NimBLECharacteristic *bleMouseIn = nullptr;
static NimBLECharacteristic *bleCcIn = nullptr;
static volatile bool bleConnected = false;

class BleServerCb : public NimBLEServerCallbacks {
  void onConnect(NimBLEServer *pServer, NimBLEConnInfo &info) override {
    bleConnected = true;
  }
  void onDisconnect(NimBLEServer *pServer, NimBLEConnInfo &info, int reason) override {
    bleConnected = false;
    NimBLEDevice::startAdvertising();
  }
};

static void bleInit() {
  NimBLEDevice::init("ESP32-S3 KB");
  NimBLEDevice::setSecurityAuth(true, false, true);
  NimBLEDevice::setSecurityIOCap(BLE_HS_IO_NO_INPUT_OUTPUT);
  NimBLEServer *srv = NimBLEDevice::createServer();
  srv->setCallbacks(new BleServerCb());
  bleHid = new NimBLEHIDDevice(srv);
  bleHid->setReportMap((uint8_t *)BLE_REPORT_MAP, sizeof(BLE_REPORT_MAP));
  bleHid->setManufacturer("ESP32-S3");
  bleHid->setPnp(0x02, 0x2EA1, 0x2B10, 0x0100);
  bleHid->setHidInfo(0x00, 0x01);
  bleHid->setBatteryLevel(100);
  bleKbIn = bleHid->getInputReport(1);
  bleMouseIn = bleHid->getInputReport(2);
  bleCcIn = bleHid->getInputReport(4);
  bleHid->getOutputReport(1);  // 键盘 LED
  bleHid->startServices();
  srv->start();
  NimBLEAdvertising *adv = NimBLEDevice::getAdvertising();
  adv->setName("ESP32-S3 KB");
  adv->addServiceUUID(NimBLEUUID((uint16_t)0x1812));
  adv->setAppearance(0x03C1);
  adv->start();
}

static void bleNotify(NimBLECharacteristic *chr, const uint8_t *data, size_t len) {
  if (bleConnected && chr) {
    chr->notify(data, len);
  }
}

// ---------------- ASCII -> HID 映射 ----------------
struct KeyMap {
  char c;
  uint8_t code;
  uint8_t mod;
};
static const KeyMap KEYMAP[] = {
    {'a', 0x04, 0}, {'b', 0x05, 0}, {'c', 0x06, 0}, {'d', 0x07, 0}, {'e', 0x08, 0},
    {'f', 0x09, 0}, {'g', 0x0A, 0}, {'h', 0x0B, 0}, {'i', 0x0C, 0}, {'j', 0x0D, 0},
    {'k', 0x0E, 0}, {'l', 0x0F, 0}, {'m', 0x10, 0}, {'n', 0x11, 0}, {'o', 0x12, 0},
    {'p', 0x13, 0}, {'q', 0x14, 0}, {'r', 0x15, 0}, {'s', 0x16, 0}, {'t', 0x17, 0},
    {'u', 0x18, 0}, {'v', 0x19, 0}, {'w', 0x1A, 0}, {'x', 0x1B, 0}, {'y', 0x1C, 0},
    {'z', 0x1D, 0},
    {'1', 0x1E, 0}, {'2', 0x1F, 0}, {'3', 0x20, 0}, {'4', 0x21, 0}, {'5', 0x22, 0},
    {'6', 0x23, 0}, {'7', 0x24, 0}, {'8', 0x25, 0}, {'9', 0x26, 0}, {'0', 0x27, 0},
    {' ', 0x2C, 0}, {'\n', 0x28, 0}, {'\t', 0x2B, 0},
    {'-', 0x2D, 0}, {'=', 0x2E, 0}, {'[', 0x2F, 0}, {']', 0x30, 0}, {'\\', 0x31, 0},
    {';', 0x33, 0}, {'\'', 0x34, 0}, {'`', 0x35, 0}, {',', 0x36, 0}, {'.', 0x37, 0},
    {'/', 0x38, 0},
    {'_', 0x2D, 2}, {'+', 0x2E, 2}, {'{', 0x2F, 2}, {'}', 0x30, 2},
    {'|', 0x31, 2}, {':', 0x33, 2}, {'"', 0x34, 2}, {'~', 0x35, 2},
    {'<', 0x36, 2}, {'>', 0x37, 2}, {'?', 0x38, 2},
    {'!', 0x1E, 2}, {'@', 0x1F, 2}, {'#', 0x20, 2}, {'$', 0x21, 2},
    {'%', 0x22, 2}, {'^', 0x23, 2}, {'&', 0x24, 2}, {'*', 0x25, 2},
    {'(', 0x26, 2}, {')', 0x27, 2},
};

static bool asciiToHid(char ch, uint8_t &code, uint8_t &mod) {
  for (auto &m : KEYMAP) {
    if (m.c == ch) {
      code = m.code;
      mod = m.mod;
      return true;
    }
  }
  char lower = (ch >= 'A' && ch <= 'Z') ? ch + 32 : ch;
  for (auto &m : KEYMAP) {
    if (m.c == lower) {
      code = m.code;
      mod = m.mod | ((ch >= 'A' && ch <= 'Z') ? 2 : 0);
      return true;
    }
  }
  return false;
}

// ---------------- 键盘输出 ----------------
// 当前按下的状态, USB 和 BLE 共用; mods 是标准 HID 修饰键字节
static uint8_t kbMods = 0;
static uint8_t kbKeys[6] = {0};
static bool kbUsbStale = false;  // USB 没连接时改过状态, USB 键盘库内部状态需要重建

static bool usbOn() {
  return tud_mounted();
}

// BLE HOGP 报告不带 Report ID 前缀 (Report ID 已在 Report Reference 描述符中)
static void kbBleSend() {
  uint8_t r[8] = {kbMods, 0, 0, 0, 0, 0, 0, 0};
  memcpy(r + 2, kbKeys, 6);
  bleNotify(bleKbIn, r, sizeof(r));
}

// 调用前确保 usbOn()
static void kbUsbSync() {
  if (!kbUsbStale) return;
  kbUsbStale = false;
  Keyboard.releaseAll();
  for (int i = 0; i < 8; i++) {
    if (kbMods & (1 << i)) Keyboard.pressRaw(0xE0 + i);
  }
  for (int i = 0; i < 6; i++) {
    if (kbKeys[i]) Keyboard.pressRaw(kbKeys[i]);
  }
}

static void kbPress(uint8_t code) {
  if (code >= 0xE0 && code <= 0xE7) {
    kbMods |= (1 << (code - 0xE0));
  } else {
    bool added = false;
    for (int i = 0; i < 6; i++) {
      if (kbKeys[i] == code) {
        added = true;
        break;
      }
      if (!kbKeys[i]) {
        kbKeys[i] = code;
        added = true;
        break;
      }
    }
    if (!added) return;  // 6 个键已按满
  }
  if (usbOn()) {
    kbUsbSync();
    Keyboard.pressRaw(code);
  } else {
    kbUsbStale = true;
  }
  kbBleSend();
}

static void kbRelease(uint8_t code) {
  if (code >= 0xE0 && code <= 0xE7) {
    kbMods &= ~(1 << (code - 0xE0));
  } else {
    for (int i = 0; i < 6; i++) {
      if (kbKeys[i] == code) kbKeys[i] = 0;
    }
  }
  if (usbOn()) {
    kbUsbSync();
    Keyboard.releaseRaw(code);
  } else {
    kbUsbStale = true;
  }
  kbBleSend();
}

static void kbReleaseAll() {
  kbMods = 0;
  memset(kbKeys, 0, sizeof(kbKeys));
  if (usbOn()) {
    kbUsbStale = false;
    Keyboard.releaseAll();
  } else {
    kbUsbStale = true;
  }
  kbBleSend();
}

static void kbSetMods(uint8_t mods) {
  for (int i = 0; i < 8; i++) {
    uint8_t bit = 1 << i;
    if ((mods & bit) && !(kbMods & bit)) kbPress(0xE0 + i);
    else if (!(mods & bit) && (kbMods & bit)) kbRelease(0xE0 + i);
  }
}

// 按一下: 先按修饰键, 再按键, 然后全部松开 (包括之前 down 按住的)
static void kbTap(uint8_t mods, uint8_t code) {
  kbSetMods(mods);
  if (code) kbPress(code);
  delay(16);
  kbReleaseAll();
  delay(4);
}

// ---------------- 鼠标输出 ----------------
static uint8_t mouseBtn = 0;
static bool mouseUsbStale = false;

// BLE 鼠标报告 (4 字节): [按键] [X] [Y] [滚轮] (BLE HOGP 不带 Report ID 前缀)
static void mouseBle(int8_t dx, int8_t dy, int8_t wheel) {
  uint8_t r[4] = {mouseBtn, (uint8_t)dx, (uint8_t)dy, (uint8_t)wheel};
  bleNotify(bleMouseIn, r, sizeof(r));
}

// 单个报告每轴最多 127, 大位移拆成多步; wheel 只在最后一步带上
static void mouseMove(long dx, long dy, int8_t wheel) {
  while (true) {
    int8_t sx = (int8_t)constrain(dx, -127, 127);
    int8_t sy = (int8_t)constrain(dy, -127, 127);
    bool last = (dx == sx && dy == sy);
    if (usbOn()) {
      if (mouseUsbStale) {
        mouseUsbStale = false;
        Mouse.buttons(mouseBtn);
      }
      Mouse.move(sx, sy, last ? wheel : 0);
    } else {
      mouseUsbStale = true;
    }
    mouseBle(sx, sy, last ? wheel : 0);
    dx -= sx;
    dy -= sy;
    if (last) break;
  }
}

static void mouseSetButtons(uint8_t b) {
  mouseBtn = b;
  if (usbOn()) {
    mouseUsbStale = false;
    Mouse.buttons(b);
  } else {
    mouseUsbStale = true;
  }
  mouseBle(0, 0, 0);
}

static void mouseClick(uint8_t b, int times) {
  for (int i = 0; i < times; i++) {
    mouseSetButtons(mouseBtn | b);
    delay(25);
    mouseSetButtons(mouseBtn & ~b);
    delay(45);
  }
}

static void mouseWheel(long n) {
  while (n != 0) {
    int8_t s = (int8_t)constrain(n, -127, 127);
    mouseMove(0, 0, s);
    n -= s;
  }
}

// ---------------- 触摸输出 ----------------
static bool touchDown = false;
static uint16_t touchX = 0, touchY = 0;
static bool lastTxOk = false;  // 最近一次触摸报告是否被手机取走

static void touchReport(bool down, uint16_t x, uint16_t y) {
  touchDown = down;
  touchX = x;
  touchY = y;
  // 记录发送结果: 手机在轮询这个端点才会成功, 可用来判断输入设备有没有被系统接受
  lastTxOk = usbOn() ? Touch.send(down ? 1 : 0, x, y) : false;
}

static void touchLift() {
  if (touchDown) {
    touchReport(false, touchX, touchY);
    delay(20);
  }
}

static void touchTap(uint16_t x, uint16_t y) {
  touchLift();
  touchReport(true, x, y);
  delay(40);
  touchReport(false, x, y);
  delay(20);
}

static void touchSwipe(uint16_t x1, uint16_t y1, uint16_t x2, uint16_t y2, long ms) {
  touchLift();
  int steps = (int)constrain(ms / 16, 4, 60);
  int stepMs = (int)(ms / steps);
  if (stepMs < 8) stepMs = 8;
  touchReport(true, x1, y1);
  delay(20);
  for (int i = 1; i <= steps; i++) {
    delay(stepMs);
    int32_t x = x1 + (int32_t)(x2 - x1) * i / steps;
    int32_t y = y1 + (int32_t)(y2 - y1) * i / steps;
    touchReport(true, (uint16_t)x, (uint16_t)y);
  }
  delay(20);
  touchReport(false, x2, y2);
  delay(20);
}

// ---------------- 系统键 (Consumer 页) ----------------
static void consumerTap(uint16_t usage) {
  if (usbOn()) ConsumerControl.press(usage);
  uint8_t r[2] = {(uint8_t)usage, (uint8_t)(usage >> 8)};
  bleNotify(bleCcIn, r, sizeof(r));
  delay(30);
  if (usbOn()) ConsumerControl.release();
  r[0] = 0;
  r[1] = 0;
  bleNotify(bleCcIn, r, sizeof(r));
}

// ---------------- 飞机灯三闪 ----------------
static const uint32_t BEACON_SEQ[][2] = {  // {时长ms, 亮?}
    {70, 1}, {70, 0}, {70, 1}, {70, 0}, {70, 1}, {70, 0}, {520, 0}
};
static const int BEACON_N = sizeof(BEACON_SEQ) / sizeof(BEACON_SEQ[0]);
static int beaconIdx = 0;
static uint32_t beaconLast = 0;
static bool beaconOn = true;

static void beaconLoop() {
  uint32_t now = millis();
  if (now - beaconLast >= BEACON_SEQ[beaconIdx][0]) {
    beaconLast = now;
    beaconIdx = (beaconIdx + 1) % BEACON_N;
    if (beaconOn && BEACON_SEQ[beaconIdx][1]) neopixelWrite(48, 90, 0, 0);
    else neopixelWrite(48, 0, 0, 0);
  }
}

// ---------------- 指令解析 ----------------
struct KeyName {
  const char *name;
  uint8_t usage;
};
static const KeyName KEY_NAMES[] = {
    {"enter", 0x28}, {"return", 0x28}, {"esc", 0x29}, {"escape", 0x29},
    {"backspace", 0x2A}, {"tab", 0x2B}, {"space", 0x2C},
    {"up", 0x52}, {"down", 0x51}, {"left", 0x50}, {"right", 0x4F},
    {"home", 0x4A}, {"end", 0x4D}, {"pgup", 0x4B}, {"pgdn", 0x4E},
    {"ins", 0x49}, {"del", 0x4C}, {"menu", 0x65}, {"apps", 0x65},
    {"capslock", 0x39}, {"printscreen", 0x46},
    {"f1", 0x3A}, {"f2", 0x3B}, {"f3", 0x3C}, {"f4", 0x3D}, {"f5", 0x3E}, {"f6", 0x3F},
    {"f7", 0x40}, {"f8", 0x41}, {"f9", 0x42}, {"f10", 0x43}, {"f11", 0x44}, {"f12", 0x45},
    {"ctrl", 0xE0}, {"shift", 0xE1}, {"alt", 0xE2}, {"gui", 0xE3}, {"meta", 0xE3}, {"win", 0xE3},
};

struct CcName {
  const char *name;
  uint16_t usage;
};
static const CcName CC_NAMES[] = {
    {"home", 0x223}, {"back", 0x224}, {"forward", 0x225}, {"refresh", 0x227},
    {"menu", 0x040}, {"search", 0x221}, {"calculator", 0x192},
    {"volup", 0x0E9}, {"voldown", 0x0EA}, {"mute", 0x0E2},
    {"play", 0x0CD}, {"next", 0x0B5}, {"prev", 0x0B6}, {"stop", 0x0B7},
    {"wakeup", 0x083}, {"sleep", 0x032}, {"power", 0x030},
};

static String lineBuf = "";
static bool lineTooLong = false;
static const int MAX_ARGS = 8;
static String tok[MAX_ARGS];
static int ntok = 0;

static void splitTok(const String &line) {
  ntok = 0;
  int start = 0;
  int n = line.length();
  while (start < n && ntok < MAX_ARGS) {
    int sp = line.indexOf(' ', start);
    if (sp < 0) sp = n;
    if (sp > start) tok[ntok++] = line.substring(start, sp);
    start = sp + 1;
  }
}

static bool parseNum(const String &s, long &out, int base) {
  if (!s.length()) return false;
  char *end;
  long v = strtol(s.c_str(), &end, base);
  if (*end) return false;
  out = v;
  return true;
}

static bool parseNumAuto(const String &s, long &out) {
  return parseNum(s, out, s.startsWith("0x") || s.startsWith("0X") ? 16 : 10);
}

static bool isHex(const String &s) {
  if (!s.length()) return false;
  for (unsigned int i = 0; i < s.length(); i++) {
    char c = s[i];
    bool ok = (c >= '0' && c <= '9') || (c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F');
    if (!ok) return false;
  }
  return true;
}

// 键参数 -> HID 键码: 名称, 2 位 hex (如 28), 或单个 ASCII 字符
static bool parseKey(const String &s, uint8_t &code, uint8_t &mod) {
  code = 0;
  mod = 0;
  for (auto &k : KEY_NAMES) {
    if (s.equalsIgnoreCase(k.name)) {
      code = k.usage;
      return true;
    }
  }
  long v;
  if (s.length() == 2 && isHex(s) && parseNum(s, v, 16) && v > 0 && v < 0xE8) {
    code = (uint8_t)v;
    return true;
  }
  if (s.startsWith("0x") && parseNum(s, v, 16) && v > 0 && v < 0xE8) {
    code = (uint8_t)v;
    return true;
  }
  if (s.length() == 1 && asciiToHid(s[0], code, mod)) {
    return true;
  }
  return false;
}

static bool parseMouseButton(const String &s, uint8_t &btn) {
  if (s.equalsIgnoreCase("left")) btn = MOUSE_LEFT;
  else if (s.equalsIgnoreCase("right")) btn = MOUSE_RIGHT;
  else if (s.equalsIgnoreCase("middle")) btn = MOUSE_MIDDLE;
  else return false;
  return true;
}

static void cmdText(const String &t) {
  int skipped = 0;
  for (unsigned int i = 0; i < t.length(); i++) {
    uint8_t code, mod;
    if (asciiToHid(t[i], code, mod)) kbTap(mod, code);
    else skipped++;
  }
  if (skipped) Cmd.printf("OK SKIP=%d\n", skipped);
  else Cmd.println("OK");
}

// 读出屏幕坐标参数 (0..32767), 超出范围就截断
static void parseTouchPos(long x, long y, uint16_t &ox, uint16_t &oy) {
  ox = (uint16_t)constrain(x, 0, TOUCH_MAX);
  oy = (uint16_t)constrain(y, 0, TOUCH_MAX);
}

static void handleLine(const String &line) {
  if (line.startsWith("text ")) {
    String t = line.substring(5);
    t.replace("\\n", "\n");
    cmdText(t);
    return;
  }

  splitTok(line);
  if (ntok == 0) return;
  const String &c = tok[0];
  long a, b, e, f, g, ms;
  uint8_t code, mod, btn;

  if (c == "ping") {
    Cmd.println("PONG");
    return;
  }
  if (c == "status") {
    // USB=手机是否已完成 USB 枚举, INIT=USB 协议栈已启动, CONN=检测到主机
    Cmd.printf("STATUS V=%d USB=%d BLE=%d TOUCH=%d INIT=%d CONN=%d RDY=%d TX=%d PROTO=%d\n", FW_VERSION, usbOn() ? 1 : 0, bleConnected ? 1 : 0, 1,
               tud_inited() ? 1 : 0, tud_connected() ? 1 : 0, Touch.ready() ? 1 : 0, lastTxOk ? 1 : 0, tud_hid_n_get_protocol(0));  // PROTO: 0=boot 1=report
    return;
  }
  if (c == "rep" && ntok >= 2 && ntok <= 8) {  // rep <id hex> <字节 hex>...  调试用: 原样发一个报告
    if (!parseNum(tok[1], a, 16)) {
      Cmd.println("ERR rep");
      return;
    }
    uint8_t data[6];
    for (int i = 2; i < ntok; i++) {
      if (!parseNum(tok[i], b, 16) || b < 0 || b > 0xFF) {
        Cmd.println("ERR rep");
        return;
      }
      data[i - 2] = (uint8_t)b;
    }
    lastTxOk = usbOn() ? Touch.sendRaw((uint8_t)a, data, ntok - 2) : false;
    Cmd.printf("OK TX=%d\n", lastTxOk ? 1 : 0);
    return;
  }
  if (c == "usbrd") {  // 软断开再连接, 让手机重新枚举
    tud_disconnect();
    delay(300);
    tud_connect();
    Cmd.println("OK");
    return;
  }
  if (c == "key" && ntok == 2) {
    if (!parseKey(tok[1], code, mod)) {
      Cmd.println("ERR key");
      return;
    }
    kbTap(mod, code);
    Cmd.println("OK");
    return;
  }
  if (c == "combo" && ntok == 3) {
    if (!parseNum(tok[1], a, 16) || a < 0 || a > 0xFF || !parseKey(tok[2], code, mod)) {
      Cmd.println("ERR combo");
      return;
    }
    kbTap((uint8_t)a | mod, code);
    Cmd.println("OK");
    return;
  }
  if (c == "down" && ntok == 2) {
    if (!parseKey(tok[1], code, mod)) {
      Cmd.println("ERR key");
      return;
    }
    if (mod & 2) kbPress(0xE1);
    kbPress(code);
    Cmd.println("OK");
    return;
  }
  if (c == "up" && ntok == 2) {
    if (!parseKey(tok[1], code, mod)) {
      Cmd.println("ERR key");
      return;
    }
    kbRelease(code);
    if (mod & 2) kbRelease(0xE1);
    Cmd.println("OK");
    return;
  }
  if (c == "upall") {
    kbReleaseAll();
    Cmd.println("OK");
    return;
  }
  if (c == "consumer" && ntok == 2) {
    if (!parseNum(tok[1], a, 16) || a <= 0 || a > 0x3FF) {
      Cmd.println("ERR consumer");
      return;
    }
    consumerTap((uint16_t)a);
    Cmd.println("OK");
    return;
  }
  if (c == "move" && ntok == 3) {
    if (!parseNumAuto(tok[1], a) || !parseNumAuto(tok[2], b)) {
      Cmd.println("ERR move");
      return;
    }
    mouseMove(a, b, 0);
    Cmd.println("OK");
    return;
  }
  if (c == "wheel" && ntok == 2) {
    if (!parseNumAuto(tok[1], a)) {
      Cmd.println("ERR wheel");
      return;
    }
    mouseWheel(a);
    Cmd.println("OK");
    return;
  }
  if (c == "click" && ntok >= 1 && ntok <= 3) {
    btn = MOUSE_LEFT;
    ms = 1;
    if (ntok >= 2 && !parseMouseButton(tok[1], btn)) {
      Cmd.println("ERR click");
      return;
    }
    if (ntok == 3 && !(parseNumAuto(tok[2], ms) && ms >= 1 && ms <= 10)) {
      Cmd.println("ERR click");
      return;
    }
    mouseClick(btn, (int)ms);
    Cmd.println("OK");
    return;
  }
  if (c == "mdown" && ntok == 2) {
    if (!parseMouseButton(tok[1], btn)) {
      Cmd.println("ERR mdown");
      return;
    }
    mouseSetButtons(mouseBtn | btn);
    Cmd.println("OK");
    return;
  }
  if (c == "mup" && ntok <= 2) {
    if (ntok == 2 && !parseMouseButton(tok[1], btn)) {
      Cmd.println("ERR mup");
      return;
    }
    mouseSetButtons(ntok == 2 ? (mouseBtn & ~btn) : 0);
    Cmd.println("OK");
    return;
  }
  if (c == "drag" && ntok == 3) {
    if (!parseNumAuto(tok[1], a) || !parseNumAuto(tok[2], b)) {
      Cmd.println("ERR drag");
      return;
    }
    mouseSetButtons(mouseBtn | MOUSE_LEFT);
    delay(20);
    mouseMove(a, b, 0);
    delay(20);
    mouseSetButtons(mouseBtn & ~MOUSE_LEFT);
    Cmd.println("OK");
    return;
  }
  if (c == "tap" && ntok == 3) {
    if (!parseNumAuto(tok[1], a) || !parseNumAuto(tok[2], b)) {
      Cmd.println("ERR tap");
      return;
    }
    parseTouchPos(a, b, touchX, touchY);
    touchTap(touchX, touchY);
    Cmd.printf("OK TX=%d\n", lastTxOk ? 1 : 0);
    return;
  }
  if (c == "swipe" && ntok >= 5 && ntok <= 6) {
    ms = 300;
    if (!parseNumAuto(tok[1], a) || !parseNumAuto(tok[2], b) || !parseNumAuto(tok[3], e) || !parseNumAuto(tok[4], f)
        || (ntok == 6 && !parseNumAuto(tok[5], g))) {
      Cmd.println("ERR swipe");
      return;
    }
    if (ntok == 6) ms = g;
    uint16_t x1, y1, x2, y2;
    parseTouchPos(a, b, x1, y1);
    parseTouchPos(e, f, x2, y2);
    touchSwipe(x1, y1, x2, y2, constrain(ms, 20, 5000));
    Cmd.println("OK");
    return;
  }
  if (c == "tdown" && ntok == 3) {
    if (!parseNumAuto(tok[1], a) || !parseNumAuto(tok[2], b)) {
      Cmd.println("ERR tdown");
      return;
    }
    touchLift();
    parseTouchPos(a, b, touchX, touchY);
    touchReport(true, touchX, touchY);
    Cmd.println("OK");
    return;
  }
  if (c == "tmove" && ntok == 3) {
    if (!parseNumAuto(tok[1], a) || !parseNumAuto(tok[2], b)) {
      Cmd.println("ERR tmove");
      return;
    }
    parseTouchPos(a, b, touchX, touchY);
    if (touchDown) touchReport(true, touchX, touchY);
    Cmd.println("OK");
    return;
  }
  if (c == "tup") {
    touchLift();
    Cmd.println("OK");
    return;
  }
  if (c == "led" && ntok == 2) {
    if (tok[1].equalsIgnoreCase("on")) {
      beaconOn = true;
    } else if (tok[1].equalsIgnoreCase("off")) {
      beaconOn = false;
      neopixelWrite(48, 0, 0, 0);
    } else {
      Cmd.println("ERR led");
      return;
    }
    Cmd.println("OK");
    return;
  }
  if (ntok == 1) {  // 系统键快捷指令: home back volup ...
    for (auto &k : CC_NAMES) {
      if (c.equalsIgnoreCase(k.name)) {
        consumerTap(k.usage);
        Cmd.println("OK");
        return;
      }
    }
  }
  Cmd.println("ERR unknown");
}

void setup() {
  Cmd.begin(115200);
  // 本编译选项 (USBMode=default, CDC/MSC/DFU on boot 都没开) 下, 核心不会自动启动 TinyUSB,
  // 必须自己启动, 否则 OTG 口上不会出现任何设备
  USB.begin();
  Keyboard.begin();
  Mouse.begin();
  ConsumerControl.begin();
  Touch.begin();
  bleInit();
  Cmd.println("READY V2");
}

void loop() {
  while (Cmd.available()) {
    char c = (char)Cmd.read();
    if (c == '\n') {
      if (lineTooLong) {
        lineTooLong = false;
        Cmd.println("ERR too long");
      } else {
        lineBuf.trim();
        if (lineBuf.length()) handleLine(lineBuf);
      }
      lineBuf = "";
    } else if (c != '\r') {
      if (lineBuf.length() < 1024) lineBuf += c;
      else lineTooLong = true;
    }
  }
  // USB 枚举状态变化时主动打一行, 电脑端不用反复查 status 就能看到插拔
  static bool usbWas = false;
  bool usbNow = usbOn();
  if (usbNow != usbWas) {
    usbWas = usbNow;
    Cmd.println(usbNow ? "EVT USB_MOUNT" : "EVT USB_UNMOUNT");
  }
  beaconLoop();
}
