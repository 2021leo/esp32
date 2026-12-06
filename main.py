import ble_hid_keyboard  # noqa: F401  开机自动启动 BLE HID 键盘

import aircraft_beacon
aircraft_beacon.start()  # 开机自动启动飞机防撞灯(三闪)red
