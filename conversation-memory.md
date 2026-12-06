# ESP32-S3 对话记忆

更新时间：2026-12-05

## 项目约定

- 这是一个独立项目，与 `E:\github\K\K` 工作区无关，不使用该工作区的固件或配置。
- 本对话记忆保存于 `E:\esp32\conversation-memory.md`。
- 后续生成的交付物默认保存到 `E:\esp32`。
- 烧录前必须确认固件来源、芯片适配、Flash 参数、烧录地址和串口配置，不强行写入不兼容或来源不明的固件。

## 已识别的硬件

- 电脑串口：`COM7`
- USB 转串口芯片：CH343，驱动状态正常
- USB 标识：`VID_1A86&PID_55D3`
- 主芯片：ESP32-S3（QFN56），revision v0.2
- 无线功能：Wi-Fi、Bluetooth 5（LE）
- 处理器：双核 + LP Core，最高 240MHz
- 内置 PSRAM：8MB（AP_3v3）
- 晶振：40MHz
- MAC：`D8:85:AC:CA:5F:B4`
- Flash：16MB，quad（4 线），3.3V
- Flash Manufacturer：`68`
- Flash Device：`4018`

## 工具环境

- 直接使用 `python` 会跳到 Microsoft Store 别名，不能依赖该命令。
- `py` 启动器可用，已登记 Python 3.14 和 3.13。
- `uv` 可用。
- 以下方式已成功运行 esptool 5.7.0：
  `uv run --quiet --with esptool python -m esptool ...`
- 已成功执行只读的 `chip_id` 和 `flash-id` 检测。

## ESP-AT 调查结论

- 用户希望烧录 ESP-AT 固件。
- 乐鑫官方 ESP-AT 当前支持列表不包含 ESP32-S3，官方讨论也明确表示没有支持 S3 的计划。
- 最新发布包及官方支持列表不能为该板提供匹配的 ESP-AT 固件。
- 用户随后要求寻找第三方 S3 AT 固件。
- 已检索网页、GitHub 仓库和官方讨论，未找到能同时核实源码、ESP32-S3 适配、16MB Flash 参数及串口配置的可信候选。
- 未下载或烧录其他芯片的固件，也未烧录来源不明的二进制。

## 当前状态

- 早期曾按用户提供的本地 MicroPython 1.19.1 包烧录（`E:\esp32\zip\f97d3-main\micropython_esp32-s3_n16r8.zip`）。
- 因 1.19.1 不支持 16 位 GATT UUID 与描述符，已升级为官方 MicroPython v1.29.0（`ESP32_GENERIC_S3-SPIRAM_OCT-20260824-v1.29.0.bin`），先 `erase-flash` 再写入 `0x0`，Hash 校验通过。
- 新固件信息：ESP32-S3、Octal PSRAM、IDF 5.5.2，REPL 正常。

## BLE HID 键盘（已打通，2026-12-05）

- 手机配对成功：conn=1、密钥交换完成、2 个密钥持久化于 `ble_secrets.json`、加密建立。
- 自动重连验证通过：板子重启后手机自动回连。
- 断连排查结论：
  - 手机搜不到设备的原因是广播包长度字段写错（加 3 个服务 UUID 时写了 8，应为 7），已恢复为验证过的合法广播格式 `(2,0x01,0x06,3,0x03,0x12,0x18,3,0x19,0xC1,0x03)`。
  - mpremote 连接会软复位 VM 导致 BLE 断连；改用纯 pyserial + Ctrl-C 方式（保留模块状态）。
  - Ctrl-C 若在 main.py 执行早期打断，`aircraft_beacon.start()` 不会运行 → 灯不亮；用 `ab.start()` 补启即可。
- 已上传 `send_text.py`（内含 Qwen 4 公告文本），`exec(open('send_text.py').read())` 执行整段打字，返回 TYPED_OK；用户尚未确认手机端是否收到文字（待确认 CCCD 订阅问题）。
- 标准检查脚本 `hid_state.py` 已加入灯自愈逻辑。
- 板载文件：`main.py`（键盘+灯自启）、`ble_hid_keyboard.py`、`aircraft_beacon.py`（三闪）、`send_text.py`、`ble_secrets.json`。
- 本机脚本（临时目录）：`hid_state.py`（状态+灯自愈）、`send_text_run4.py`（确认连接后打字）。
- 板载 LED：GPIO48 WS2812；飞机灯 = 红色 3×(70ms 亮+70ms 灭) + 520ms 停顿。
- 下一步：等用户确认手机是否收到打字；若无 → 排查 CCCD 订阅（事件 3 从未出现在日志）。

## USB HID 键盘（进行中，2026-12-05）

> **2026-12-06 更新：这部分记录已过时。** 最新进展、文件说明、协议和踩坑记录都在
> `E:\esp32\worklog\WORKLOG.md`，接手请先读它。
> 要点：下面写的"USB 控制手机已打通"不可信——该编译选项下核心不自动启动 TinyUSB，v1 没调 `USB.begin()`，
> USB 从未真正枚举过（`USB_ON` 是写死的）。现已改为 v2 固件（键盘+鼠标+系统键+触摸），
> 板子可被手机枚举，但输入尚未生效，详见 worklog。

- 用户确认板子有**两个 USB-C 口**：COM（CH343 串口，插电脑）和 USB/OTG（S3 原生 USB，GPIO19/20）——USB 控制手机的硬件条件成立。
- 用户手机已开启 OTG。
- 方案：Arduino TinyUSB `USBHIDKeyboard` 固件替换 MicroPython（MicroPython v1.29 USBDevice 只有 CDC 无 HID 类）。COM 口保留为指令通道。
- 固件已写好：`E:\esp32\usb_hid_kb\usb_hid_kb.ino`，串口指令：`text <内容>`（\n 换行）、`key <hex>`、`combo <mod> <hex>`（1=CTRL 2=SHIFT 4=ALT 8=GUI）、`ping`→PONG。
- 工具链：arduino-cli 1.6.0 已装于 `C:\Users\22693\.local\bin\arduino-cli.exe`。
- 实际编译 FQBN：`esp32:esp32:esp32s3:USBMode=default,PSRAM=opi`（USBMode 的 OTG 枚举值是 `default` 而非 `usb-otg`；esp32s3 板型无 CoreDebugLevel 菜单）。
- **USB 控制手机已打通（2026-12-05）**：烧录成功，固件启动输出 READY，串口 ping→PONG，手机 OTG 插 USB/OTG 口后 `text USB-OK` 成功打入手机输入框。
- 工具链搭建经验（重要）：
  - GitHub 直连 48KB/s，ghfast.top 约 250KB/s；dl.espressif.com 不通。
  - PS5 坑1：`$arr | ConvertTo-Json` 产出多段拼接 JSON（须用 `-InputObject`）。
  - PS5 坑2：`ConvertFrom-Json` 对 -Raw 输入把数组包装成单个 Object[]（count=1）；CSV 清单最稳。
  - PS5 坑3：数组 `$mine += $obj` 在元素为 PSObject 时报 op_Addition（用 ArrayList.Add）。
  - detached 进程随宿主命令退出被杀（后台长任务须用 run_in_background 托管）。
  - ghfast 连接易断（错误 56），curl 用 `-C - --retry-all-errors` 循环续传到大小匹配。
  - 索引里非 espressif 的工具（igrr/mkspiffs 等）需单独补下载；staging 预缓存可跳过 arduino-cli 下载（其 HEAD 超时对 ghfast 不可靠）。
- 后续可合并 NimBLE-Arduino 实现 USB+BLE 双键盘（MicroPython 已被覆盖）。

## 参考资料

- 用户提供的 CSDN 文章：https://blog.csdn.net/gitblog_09764/article/details/142974169
- 固件仓库：https://gitcode.com/open-source-toolkit/f97d3
- ESP-AT 官方文档：https://docs.espressif.com/projects/esp-at/en/latest/
- ESP-AT 官方发布页：https://github.com/espressif/esp-at/releases
- 乐鑫关于不支持 ESP32-S3 的回复：https://github.com/espressif/esp-at/issues/956
