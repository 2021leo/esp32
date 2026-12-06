# esp32-phone-ctl — 用 ESP32 远程操控手机

这个项目把一块 **ESP32-S3** 变成手机的"键盘 + 鼠标"（HID 设备），让你能坐在电脑前，
用串口命令远程操作一台 Android 手机：打字、点按、滑动、按系统键、开 App、搜东西、看评论……
手机不需要装任何 App、不需要 root、不需要开 USB 调试——对手机来说，ESP32 就是一个普通的
蓝牙键盘/鼠标，或者插着 OTG 线的 USB 键盘/鼠标。

## 它能干什么（真实用过的例子）

- 在手机上打开抖音、搜索"吃啥给我来一口"、按"最新发布"排序、点开视频
- 让手机播放音乐、调节音量、锁屏/亮屏
- 给手机"打字"（英文/数字/符号）、按回车、返回、Home
- 原理上任何能用键鼠完成的手机操作都可以

## 架构

```
电脑 (Python 脚本)
   │  串口 COM7 @115200
   ▼
ESP32-S3 (usb_hid_kb/usb_hid_kb.ino 固件)
   │  ① BLE HID 蓝牙  ← 手机开了蓝牙就连上, 不用插线
   │  ② USB HID (OTG) ← 插线时走 USB
   ▼
Android 手机
```

- **手机画面怎么看**：用手机自带的"互传/投屏"把画面投到电脑上一个叫 `手机屏幕` 的窗口，
  脚本对这个窗口截图来做"所见即所点"的验证。
- **电脑怎么发命令**：`espctl.py` 通过串口把一行行指令发给 ESP32，固件转成 HID 报文发给手机。

## 快速上手

```powershell
# 所有命令都在 e:\esp32 下执行 (espctl.py 用 uv 管理 pyserial 依赖)
uv run espctl.py status          # 看固件版本 / USB / 蓝牙连接状态
uv run espctl.py home            # 按 Android 的 Home 键
uv run espctl.py text douyin     # 打英文字母 (中文打不了, 见下文)
uv run espctl.py key enter       # 回车
uv run espctl.py swipe 540 800 540 1500 200   # 屏幕像素坐标滑动 (USB 通路下校准过)
uv run espctl.py tap 338 636     # 点屏幕坐标 (USB 通路下约 1~8 秒完成)
uv run espctl.py scroll down     # 上滑看下一条内容
uv run espctl.py play            # 媒体播放键, volup/voldown 音量, wakeup 亮屏
uv run espctl.py live            # 交互模式: 电脑键盘直接当手机键盘用
```

中文没法直接打（HID 键盘协议没有中文）。实战做法是**用输入法的拼音联想**：
在中文输入法下打 `douyin`，候选栏会出现"抖音"；搜索框里打 `chisha` + `geiwolaiyikou`，
抖音的联想会直接给出"吃啥给我来一口"，点它即可。

## 两种通路，行为不一样（重要）

| | USB (OTG 线) | 蓝牙 BLE |
|---|---|---|
| 连接 | 插线，同时给手机充电 | 手机蓝牙配对即可 |
| `tap`/`swipe` 坐标 | 按 1080x2400 校准过，基本一次到位 | **不适用**，鼠标单位→屏幕像素的比例不是 1:1 |
| 鼠标移动 | 慢速不加加速 | 比例不稳定（实测约 1.75~2.5，还会漂移） |

### 蓝牙通路怎么点得准：视觉伺服（本项目踩坑后的成熟做法）

蓝牙下无法盲算坐标，改成闭环：

1. `espctl.py move -5000 -5000`（连发两三次更稳）把指针撞到屏幕左上角
2. `py -I tools/phone_shot.py shots/x.png` 截投屏窗口
3. `uv run tools/find_ptr.py shots/x.png` 自动找指针（浅色背景上指针是**纯黑箭头**，
   深色背景/可点元素上是**白色手型**——变成手型说明已经悬停在可点目标上）
4. 看不准就用 `tools/crop.py` 裁剪放大对比
5. 小步 `move` 修正 → 截图 → 再修正，指尖对准后 `espctl.py click left`
6. 每次点击后截图验证页面真的变了

要点：单次大 `move`（如 300+）和连续小步走的比例不一样，别攒大步；一次只动一段，
每段都截图确认。慢是慢，但稳。

## tools/ 目录

| 文件 | 用途 |
|---|---|
| `phone_shot.py` | 对投屏窗口截图（指针位置验证全靠它） |
| `find_ptr.py` | 在截图里自动找鼠标指针（黑箭头连通块检测，输出 tip 包围盒） |
| `crop.py` | 裁剪并放大截图局部，肉眼核对细节 |
| `dump.py` | 把截图区域打成 ASCII 灰度图，精确到像素 |
| `sample.py` | 统计区域颜色（当初用来确认指针是纯黑填充） |
| `servo.py` | 从左上角小步慢走到指定鼠标单位坐标并截图 |
| `calib.py` / `steptest.py` / `ptrtest.py` / `cal_diff.py` | 蓝牙鼠标比例的标定实验脚本 |

## 已知限制 / 注意事项

- 这台 vivo 手机**不认 USB 触摸屏报告**（`ttap`/`tswipe` 发送成功但屏幕无反应），
  所以定位一律走相对鼠标，固件里触摸报告留作以后改描述符再用。
- 蓝牙 HID 相对移动单报上限 ±127，固件会自动拆分大位移，但 rapid 发送可能丢报，
  所以 `move -5000 -5000` 要连发几次才可靠回角。
- 投屏窗口位置/大小变了，坐标观感就变了，但手机像素坐标（USB 通路）不受影响。
- 手机电量低时记得插线（蓝牙 HID 本身很省电）。
- 更多踩坑记录见 [worklog/WORKLOG.md](worklog/WORKLOG.md)。

## 文件总览

```
espctl.py            电脑端主控脚本 (串口 → ESP32 → HID)
espctl.cmd           PowerShell 包装
espctl.json          配置: 串口号 / 手机分辨率
usb_hid_kb/          ESP32-S3 固件 (Arduino, v2: 键盘+鼠标+系统键+触摸)
ble_hid_keyboard.py  早期 MicroPython BLE 键盘实验稿
tools/               截图/找指针/标定等辅助脚本
shots/               截图输出
worklog/WORKLOG.md   逐步踩坑与结论记录
```
