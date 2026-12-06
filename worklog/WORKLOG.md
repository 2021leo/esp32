# ESP32 控制手机 —— 工作日志 (给接手的人/AI)

最后更新: 2026-12-06 17:00 左右
状态: **部分打通**: USB 已通, 系统键 (Home/音量) 已验证可用; 触摸点按不生效; 键盘、鼠标待测。详见第 5 节。

## 0. 三分钟了解现状

- 目标: 电脑 → ESP32-S3 → 手机(USB OTG, 模拟键盘/鼠标/触摸), 手机画面靠 vivo 互传投到电脑, ESP32 只负责发输入。
- 板子: ESP32-S3 N16R8, COM7 (CH343)。板子有**两个 USB-C 口**: COM 口接电脑, USB/OTG 口接手机。
- 手机: vivo, OTG 已开, 已和电脑用互传"连接电脑"。分辨率按 1080x2400 (投屏宽高比 2.23 推算, 未实测校准)。
- 固件: Arduino (esp32 core 4.0.0 + NimBLE-Arduino 2.6.0), 源码 `E:\esp32\usb_hid_kb\usb_hid_kb.ino`。
- 电脑端工具: `E:\esp32\espctl.py`。

## 1. 文件一览

| 路径 | 用途 |
|---|---|
| `usb_hid_kb/usb_hid_kb.ino` | v2 固件: 键盘 + 鼠标 + 系统键 + 触摸屏 (USB), 键盘/鼠标/系统键 (BLE) |
| `usb_hid_kb_v1_keyboard_only/` | v1 备份, 可原样重编回退 (只有键盘, 实际上 USB 从没工作过, 见第 4 节) |
| `espctl.py` | 电脑端控制工具 (命令行 + `live` 交互模式)。`uv run espctl.py --help` |
| `espctl.cmd` | 快捷入口: `espctl ping` / `espctl text hello` / `espctl live` |
| `espctl.json` | 保存的串口和屏幕分辨率 (当前 COM7, 1080x2400) |
| `build/usb_hid_kb/` | 编译产物 (.ino.bin / bootloader / partitions / merged.bin) |
| `tools/check_hid_desc.py` | 静态检查编译出的固件里的 HID 描述符 (报告 ID 冲突、字节对齐、发送长度) |
| `tools/phone_shot.py` | 窗口级截取电脑上"手机屏幕"投屏窗口 → `shots/phone.png`, 用来自己看手机画面 |
| `shots/` | 截图, 临时文件, 可随时删 |
| `conversation-memory.md` | 早期对话记忆 (MicroPython 时代 + USB 键盘起步) |

## 2. 怎么编译、烧录、验证

```bash
cd /e/esp32
# 编译 (约 4 分钟, 不动板子)
/c/Users/22693/.local/bin/arduino-cli.exe compile \
  --fqbn "esp32:esp32:esp32s3:USBMode=default,PSRAM=opi" \
  --output-dir /e/esp32/build/usb_hid_kb usb_hid_kb
# 检查描述符
py -I tools/check_hid_desc.py
# 烧录 (板子会重启)
B=build/usb_hid_kb
BA="C:/Users/22693/AppData/Local/Arduino15/packages/esp32/hardware/esp32/4.0.0/tools/partitions/boot_app0.bin"
uv run --quiet --with esptool python -m esptool --chip esp32s3 --port COM7 --baud 460800 write-flash \
  0x0 "$B/usb_hid_kb.ino.bootloader.bin" 0x8000 "$B/usb_hid_kb.ino.partitions.bin" \
  0xe000 "$BA" 0x10000 "$B/usb_hid_kb.ino.bin"
# 烧完看状态
uv run --quiet espctl.py status
# 看手机画面
py -I tools/phone_shot.py E:/esp32/shots/phone.png   # 然后 Read 这个 png
```

烧录参数: DIO / 80MHz / 4MB 布局, 与 v1 相同 (板上是 16MB, 只用前 4MB)。应用最大 1310720 字节。

## 3. 串口协议 (固件 → 电脑端工具)

一行一条指令, `115200`, `\n` 结尾, 每条回一行 (`OK` / `ERR xxx` / `PONG` / `STATUS ...`)。

```
ping | status | usbrd
text <ASCII>            \n 换行
key <名称|2位hex>       enter esc backspace tab space up down left right home end pgup pgdn del ins f1..f12
combo <mod hex> <键>    mod: 1=CTRL 2=SHIFT 4=ALT 8=GUI
down <键> / up <键> / upall
home back menu search volup voldown mute play next prev stop wakeup sleep power | consumer <hex>
move <dx> <dy> | wheel <n> | click [left|right|middle] [次数] | mdown <键> | mup [键] | drag <dx> <dy>
tap <x> <y> | swipe <x1> <y1> <x2> <y2> [毫秒] | tdown / tmove / tup     坐标 0..32767 归一化
led on|off
```

`status` 字段: `V=2 USB= BLE= TOUCH= INIT= CONN= RDY= TX=`
- USB = 手机已完成 USB 枚举 (tud_mounted)
- INIT = USB 协议栈已启动, CONN = 总线复位并收到首包 (tud_connected)
- RDY = HID 中断端点空闲, TX = 最近一次触摸报告被手机取走

## 4. 已确认的事实 (踩过的坑, 别再走一遍)

1. **这套编译选项下核心不会自动启动 TinyUSB**。`ARDUINO_USB_CDC_ON_BOOT/MSC/DFU` 都是 0, 核心 `main.cpp` 里的 `USB.begin()` 没被编进去。固件必须自己调 `USB.begin()`。v1 没调, 所以 **v1 的 USB 键盘从来没工作过** (记忆里写的"USB-OK 打入手机"不可信; v1 的 `USB_ON` 是写死的)。
2. **v1 打字母不出字**: `Keyboard.press(原始键码)` 会把键码当 ASCII 去查 `KeyboardLayout_en_US` 表, 控制字符位置全是 0。v2 统一用 `pressRaw()`。
3. **报告 ID**: Arduino 库里系统键 (ConsumerControl) 的报告 ID 固定是 4 (枚举 KEYBOARD=1 MOUSE=2 GAMEPAD=3 CONSUMER=4)。触摸屏用 7。曾撞过一次。
4. **USB 鼠标报告是 5 字节** (库的 hid_mouse_report_t 带 AC Pan); 自己写的 BLE 鼠标是 4 字节, 固件发送长度必须和描述符一致。
5. USB 的四个 HID 设备 (键盘/鼠标/系统键/触摸) 会合并进**同一个 HID 接口**, 顺序 = 全局对象声明顺序, 每个用自己的报告 ID。
6. 用 `tud_mounted()` 判断手机是否枚举完成。**不要**在没有枚举时调 HID 发送函数, 否则每次会卡 100ms 超时。
7. `python` 命令会跳到微软商店, 用 `py` 或 `uv run`。
8. 手机没识别时, **把电脑那根 COM 线拔掉再插回**就会重新枚举 (烧录后板子重启, 手机侧有时不会重新识别)。
9. 投屏窗口在另一块显示器上 (窗口位置 x≈3328), 整屏截图抓不到, 要用 `tools/phone_shot.py` (PrintWindow)。投屏里**看不到鼠标指针**。
10. 投屏窗口里手机画面区域约 x 19..431, y 83..1000 (412x917)。

## 5. 当前状态 (接手从这里开始) — 2026-12-06 17:05 更新

板子已被手机枚举: `STATUS V=2 USB=1 INIT=1 CONN=1 RDY=1 PROTO=1` (PROTO=1 即报告协议, 正常)。

**逐项实测结果 (都对着投屏截图确认过):**

| 功能 | 结果 |
|---|---|
| 系统键 `home` | ✅ 回到桌面 |
| 系统键 音量 (原始报告 `rep 4 e9 00`) | ✅ 弹出音量条 |
| 系统键 `volup` / `back` (在广告弹窗页面上测的) | ❌ 当时没反应 —— 该页面可能屏蔽, **需要在桌面上重测** |
| 触摸 `tap` (点"工具"文件夹) | ❌ TX=1 但没打开 |
| 触摸 `swipe` (桌面翻页) | ❌ 没翻页, 页码仍是 1/12 |
| 键盘 `text` / `key` | 未测 (需要一个文本框) |
| 鼠标 `move` / `click` | 未测出效果 (投屏看不到指针) |

结论: **系统键通道已通**; **触摸屏没被系统接受** (报告送到了, 但不产生点击)。
之前"全部没反应"是因为当时 QQ 音乐停在一个广告弹窗页上, 那个页面对 Home 也不响应。

可用调试指令:
- `rep <id hex> <字节 hex>...` 原样发任意报告, 回 `OK TX=0|1`。ID: 1=键盘(8字节) 2=鼠标(5字节) 4=系统键(2字节) 7=触摸(6字节)
  - 键盘按 a: `rep 1 00 00 04 00 00 00 00 00`, 松开 `rep 1 00 00 00 00 00 00 00 00`
  - 音量+: `rep 4 e9 00` 然后 `rep 4 00 00`; Home: `rep 4 23 02` 然后 `rep 4 00 00`; 返回: `rep 4 24 02`
  - 鼠标右移 80: `rep 2 00 50 00 00 00`
- `status` 字段含 `PROTO=`。

每次烧录后的固定动作: 板子重启后手机**不会**重新识别 (`USB=0`), `usbrd` 软重连也无效,
需要**请用户把接电脑的 COM 线拔掉等 5 秒再插回** (插回后 `USB=1`)。尽量一次烧录多带调试手段。

**供电注意**: 手机做 USB 主机时是它在给板子供电, 手机不会充电 (当时电量只有 12%)。
手机要边充边控的话, USB 这条线走不通, 得用蓝牙 (见第 6 节, 未测)。

下一步建议:
1. 在桌面上重测 `back` / `volup` / `voldown`; 测键盘 (打开一个搜索框或备忘录再 `text`); 测鼠标。
2. 触摸不生效的处理方向 (按代价从低到高):
   - a. 内核 `hid-multitouch` 对没有 Contact ID 的单点触摸描述符可能不认 → 给触摸描述符加
     `Contact ID` / `Contact Count Maximum` 特性报告, 或改成标准 Win8 风格; 每改一次都要重烧 + 拔插。
   - b. 放弃绝对触摸, 用相对鼠标做绝对定位: 先大幅负向移动撞到屏幕左上角, 停 150ms 让速度估计清零,
     再以每步 ≤3px、每 10ms 一步 (合成速度 <450px/s, Android 不做指针加速) 滑到目标点后单击。慢 (跨屏约 8 秒) 但不需要内核支持。
   - c. 蓝牙 HID 里带触摸/鼠标, 彻底不占 USB 口。
3. 全部通了之后: 校准坐标 (投屏里手机画面区域 412x917, 对应 1080x2400), 更新本文件。

## 6. BLE (蓝牙) 说明

NimBLE 设备名 "ESP32-S3 KB", 键盘/鼠标/系统键三个报告 (ID 1/2/4)。本轮**没有测过蓝牙**, 手机当前蓝牙未连接 (`BLE=0`)。MicroPython 时代配对过的密钥存在 `ble_secrets.json`, Arduino 固件用的是 NVS, 需要重新配对。

## 7. 用户偏好 (从对话里观察到的)

- 用中文交流, 回答很短。希望 AI **自己看电脑上的投屏画面来验证**, 不要反复让用户描述。
- 已同意烧录 v2; 同一固件的小修复重烧可以直接做, 但每次要说明改了什么。

## 8. 2026-12-06 17:05 最终实测 (手机快没电时停下, 手机已回桌面第 1 页)

`STATUS V=2 USB=1 INIT=1 CONN=1 RDY=1 PROTO=1`, 以下都是对着投屏截图确认的:

| 功能 | 结果 |
|---|---|
| `home` | ✅ 回桌面 |
| `back` | ✅ 关闭打开的文件夹 |
| 音量 (`rep 4 e9 00`) | ✅ 出音量条 |
| `text "123"` | ✅ 拨号盘里出现 123 |
| `tap 438 561` (鼠标定位方式) | ✅ 打开"工具"文件夹 |
| `swipe 900 1200 200 1200` | ✅ 桌面翻到 2/12 |
| `key esc` | ❌ 没关掉文件夹 (应用层不响应 Esc, 用 `back`) |
| 触摸屏报告 (`tap` 原始版, 现 `ttap`) | ❌ 报告送达但不产生点击 |

`espctl.py` 的 `tap` / `swipe` / `scroll` 已经改成走**相对鼠标定位** (`Board.mouse_goto`),
触摸屏原始版本保留为 `ttap` / `tswipe`。定位速度: 近处约 1 秒, 跨屏约 7 秒 (753 步)。
投屏里**能看到鼠标指针** (之前看不到是当时还没点过)。
`tools/mouse_goto.py` 是同样的算法的独立脚本版。

没做的: 蓝牙通路完全没测; `espctl live` 交互模式没实测; 坐标没做精细校准 (按 1080x2400 一次就对)。

## 9. 蓝牙鼠标实测 (2026-12-06 晚, 手机经 BLE HID 连接, USB 未插)

- BLE 通路下键盘/系统键/回车/滑动都可用, 但 `espctl tap` 的坐标换算**不适用**: 蓝牙鼠标单位→手机像素的比例和 USB 不同, 直接按 1080x2400 换算会点偏。
- 实测可行方法: **视觉伺服** — 移动指针 → `phone_shot.py` 截图 → 在图里找指针 → 小步修正 → 到位后 click。
- 指针外观: 浅色背景是黑箭头 (纯黑填充, 无白边), 深色背景/可点元素上是白色手型; 悬停链接变手型可当"已瞄准"提示。
- 单次大 move (如 300) 有加速度, 小步 (≤30) 近似线性; 比例约 1.75 手机px/单位, 但不恒定, 只能靠截图闭环。
- 新工具: `tools/find_ptr.py` (自动找黑箭头连通块, 输出 tip 包围盒, 会漏掉边缘/手型), `tools/crop.py` (裁剪放大), `tools/dump.py` (ASCII 灰度), `tools/sample.py` (颜色采样), `tools/cal_diff.py` (PNG 无损解码可复用), `tools/calib.py`/`steptest.py`/`ptrtest.py` (标定实验)。
- 实战流程 (打开抖音): home → 桌面下滑出全局搜索 → `text douyin` → 搜索结果点"抖音"条目其实是**短信落地页** (应用商店"打开"按钮) → 商店详情页点"打开"启动 App。点标题文字比点图标更容易命中。
- 回车键在全局搜索=执行搜索, 不是启动第一个结果。
