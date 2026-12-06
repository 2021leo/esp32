"""ESP32-S3 板载 WS2812 飞机防撞灯效果

航空信标节奏: 红色三闪 + 停顿, 每周期约 1 秒。

用法:
    import aircraft_beacon as ab
    ab.start()   # 开始闪烁(后台线程, 不阻塞 REPL)
    ab.stop()    # 停止并熄灭
"""

import machine
import neopixel
import _thread
import time

ON = (90, 0, 0)  # 红色, 亮度 90
OFF = (0, 0, 0)

_running = False
_thread_id = None


def _loop():
    np = neopixel.NeoPixel(machine.Pin(48), 1)
    while _running:
        # 三闪: 亮 70ms - 灭 70ms - 亮 70ms - 灭 70ms - 亮 70ms - 灭 660ms
        for _ in range(3):
            np[0] = ON
            np.write()
            time.sleep(0.07)
            np[0] = OFF
            np.write()
            time.sleep(0.07)
        time.sleep(0.52)


def start():
    global _running, _thread_id
    if _thread_id is None:
        _running = True
        _thread_id = _thread.start_new_thread(_loop, ())


def stop():
    global _running, _thread_id
    _running = False
    _thread_id = None
    np = neopixel.NeoPixel(machine.Pin(48), 1)
    np[0] = OFF
    np.write()
