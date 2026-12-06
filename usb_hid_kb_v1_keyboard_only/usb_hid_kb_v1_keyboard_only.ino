#include "USBHIDKeyboard.h"
#include <NimBLEDevice.h>
#include <NimBLEHIDDevice.h>
#include <NimBLEServer.h>

// ESP32-S3 双通道 HID 键盘固件
// - USB/OTG 口: USB 键盘 (TinyUSB)
// - BLE: 蓝牙键盘 "ESP32-S3 KB" (NimBLE)
// - COM 口 (UART0/CH343): 指令通道 115200
//   text <内容>        打字 (\n 换行, 支持 \\n)
//   key <hex>          单键
//   combo <mod> <hex>  组合键 (1=CTRL 2=SHIFT 4=ALT 8=GUI)
//   ping               回复 PONG
// - 板载 WS2812 (GPIO48): 飞机防撞灯三闪

USBHIDKeyboard Keyboard;
HardwareSerial Cmd(0);

// ---------------- BLE HID ----------------
static const uint8_t REPORT_MAP[] = {
    0x05, 0x01, 0x09, 0x06, 0xA1, 0x01, 0x85, 0x01,
    0x05, 0x07, 0x19, 0xE0, 0x29, 0xE7, 0x15, 0x00, 0x25, 0x01,
    0x75, 0x01, 0x95, 0x08, 0x81, 0x02,
    0x95, 0x01, 0x75, 0x08, 0x81, 0x01,
    0x95, 0x05, 0x75, 0x01, 0x05, 0x08, 0x19, 0x01, 0x29, 0x05, 0x91, 0x02,
    0x95, 0x01, 0x75, 0x03, 0x91, 0x01,
    0x95, 0x06, 0x75, 0x08, 0x15, 0x00, 0x25, 0x65, 0x05, 0x07,
    0x19, 0x00, 0x29, 0x65, 0x81, 0x00,
    0xC0,
};

static NimBLEHIDDevice* bleHid = nullptr;
static NimBLECharacteristic* bleInput = nullptr;
static volatile bool bleConnected = false;

class BleServerCb : public NimBLEServerCallbacks {
    void onConnect(NimBLEServer* pServer, NimBLEConnInfo& info) override {
        bleConnected = true;
    }
    void onDisconnect(NimBLEServer* pServer, NimBLEConnInfo& info, int reason) override {
        bleConnected = false;
        NimBLEDevice::startAdvertising();
    }
};

static void bleSendReport(uint8_t mod, uint8_t key) {
    if (!bleConnected || !bleInput) return;
    uint8_t r[9] = { 0x01, mod, 0, 0, 0, 0, 0, 0, 0 };
    r[2] = 0;
    r[3] = key;
    bleInput->setValue(r, 9);
    bleInput->notify();
}

static void bleSendRelease() {
    if (!bleConnected || !bleInput) return;
    uint8_t r[9] = { 0x01, 0, 0, 0, 0, 0, 0, 0, 0 };
    bleInput->setValue(r, 9);
    bleInput->notify();
}

static void bleInit() {
    NimBLEDevice::init("ESP32-S3 KB");
    NimBLEDevice::setSecurityAuth(true, false, true);
    NimBLEDevice::setSecurityIOCap(BLE_HS_IO_NO_INPUT_OUTPUT);
    NimBLEServer* srv = NimBLEDevice::createServer();
    srv->setCallbacks(new BleServerCb());
    bleHid = new NimBLEHIDDevice(srv);
    bleHid->setReportMap((uint8_t*)REPORT_MAP, sizeof(REPORT_MAP));
    bleHid->setManufacturer("ESP32-S3");
    bleInput = bleHid->getInputReport(1);
    bleHid->startServices();
    NimBLEAdvertising* adv = NimBLEDevice::getAdvertising();
    adv->addServiceUUID(NimBLEUUID((uint16_t)0x1812));
    adv->setAppearance(0x03C1);
    adv->start();
}

// ---------------- ASCII -> HID 映射 ----------------
struct KeyMap { char c; uint8_t code; uint8_t mod; };
static const KeyMap KEYMAP[] = {
    {'a',0x04,0},{'b',0x05,0},{'c',0x06,0},{'d',0x07,0},{'e',0x08,0},
    {'f',0x09,0},{'g',0x0A,0},{'h',0x0B,0},{'i',0x0C,0},{'j',0x0D,0},
    {'k',0x0E,0},{'l',0x0F,0},{'m',0x10,0},{'n',0x11,0},{'o',0x12,0},
    {'p',0x13,0},{'q',0x14,0},{'r',0x15,0},{'s',0x16,0},{'t',0x17,0},
    {'u',0x18,0},{'v',0x19,0},{'w',0x1A,0},{'x',0x1B,0},{'y',0x1C,0},
    {'z',0x1D,0},
    {'1',0x1E,0},{'2',0x1F,0},{'3',0x20,0},{'4',0x21,0},{'5',0x22,0},
    {'6',0x23,0},{'7',0x24,0},{'8',0x25,0},{'9',0x26,0},{'0',0x27,0},
    {' ',0x2C,0},{'\n',0x28,0},{'\t',0x2B,0},
    {'-',0x2D,0},{'=',0x2E,0},{'[',0x2F,0},{']',0x30,0},{'\\',0x31,0},
    {';',0x33,0},{'\'',0x34,0},{'`',0x35,0},{',',0x36,0},{'.',0x37,0},
    {'/',0x38,0},
    {'_',0x2D,2},{'+',0x2E,2},{'{',0x2F,2},{'}',0x30,2},{'|',0x31,2},
    {':',0x33,2},{'"',0x34,2},{'~',0x35,2},{'<',0x36,2},{'>',0x37,2},
    {'?',0x38,2},
    {'!',0x1E,2},{'@',0x1F,2},{'#',0x20,2},{'$',0x21,2},{'%',0x22,2},
    {'^',0x23,2},{'&',0x24,2},{'*',0x25,2},{'(',0x26,2},{')',0x27,2},
};

static bool asciiToHid(char ch, uint8_t& code, uint8_t& mod) {
    for (auto& m : KEYMAP) {
        if (m.c == ch) { code = m.code; mod = m.mod; return true; }
    }
    char lower = (ch >= 'A' && ch <= 'Z') ? ch + 32 : ch;
    for (auto& m : KEYMAP) {
        if (m.c == lower) { code = m.code; mod = m.mod | ((ch >= 'A' && ch <= 'Z') ? 2 : 0); return true; }
    }
    return false;
}

// 双通道打一个字符
static void typeChar(char ch) {
    uint8_t code, mod;
    if (!asciiToHid(ch, code, mod)) return;
    if (mod & 2) Keyboard.press(KEY_LEFT_SHIFT);
    Keyboard.press(code);
    bleSendReport(mod, code);
    delay(15);
    Keyboard.releaseAll();
    bleSendRelease();
    delay(5);
}

// 双通道按键 (key/combo 指令)
static void tapKey(uint8_t mod, uint8_t code) {
    if (mod & 1) Keyboard.press(KEY_LEFT_CTRL);
    if (mod & 2) Keyboard.press(KEY_LEFT_SHIFT);
    if (mod & 4) Keyboard.press(KEY_LEFT_ALT);
    if (mod & 8) Keyboard.press(KEY_LEFT_GUI);
    Keyboard.press(code);
    bleSendReport(mod, code);
    delay(20);
    Keyboard.releaseAll();
    bleSendRelease();
}

// ---------------- 飞机灯三闪 ----------------
static const uint32_t BEACON_SEQ[][2] = {  // {时长ms, 亮?}
    {70,1},{70,0},{70,1},{70,0},{70,1},{70,0},{520,0}
};
static const int BEACON_N = sizeof(BEACON_SEQ) / sizeof(BEACON_SEQ[0]);
static int beaconIdx = 0;
static uint32_t beaconLast = 0;

static void beaconLoop() {
    uint32_t now = millis();
    if (now - beaconLast >= BEACON_SEQ[beaconIdx][0]) {
        beaconLast = now;
        beaconIdx = (beaconIdx + 1) % BEACON_N;
        if (BEACON_SEQ[beaconIdx][1]) neopixelWrite(48, 90, 0, 0);
        else neopixelWrite(48, 0, 0, 0);
    }
}

// ---------------- 串口指令 ----------------
static String lineBuf = "";

static void handleLine(const String& line) {
    if (line == "ping") {
        Cmd.println("PONG");
    } else if (line.startsWith("text ")) {
        String t = line.substring(5);
        t.replace("\\n", "\n");
        for (unsigned int i = 0; i < t.length(); i++) typeChar(t[i]);
        Cmd.println("OK");
    } else if (line.startsWith("key ")) {
        tapKey(0, (uint8_t)strtoul(line.substring(4).c_str(), NULL, 16));
        Cmd.println("OK");
    } else if (line.startsWith("combo ")) {
        int sp = line.indexOf(' ', 6);
        if (sp > 0) {
            tapKey((uint8_t)strtoul(line.substring(6, sp).c_str(), NULL, 16),
                   (uint8_t)strtoul(line.substring(sp + 1).c_str(), NULL, 16));
            Cmd.println("OK");
        }
    } else if (line.startsWith("status")) {
        Cmd.printf("USB_ON BLE%d\n", bleConnected ? 1 : 0);
    } else if (line.length() > 0) {
        Cmd.println("ERR");
    }
}

void setup() {
    Cmd.begin(115200);
    Keyboard.begin();
    bleInit();
    Cmd.println("READY");
}

void loop() {
    while (Cmd.available()) {
        char c = (char)Cmd.read();
        if (c == '\n') {
            lineBuf.trim();
            handleLine(lineBuf);
            lineBuf = "";
        } else if (c != '\r') {
            lineBuf += c;
        }
    }
    beaconLoop();
}
