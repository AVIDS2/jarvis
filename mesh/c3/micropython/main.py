"""Run on a dedicated, verified ESP32-C3 with MicroPython over USB serial."""
import os
import select
import sys
import time
from machine import Pin
from controller import Controller

button = Pin(4, Pin.IN, Pin.PULL_UP)
motion = Pin(5, Pin.IN, Pin.PULL_DOWN)
indicator = Pin(6, Pin.OUT)
stream = select.poll()
stream.register(sys.stdin, select.POLLIN)
link = None
if "wifi.local.json" in os.listdir():
    from wifi_link import Link
    link = Link()
device = Controller(os.urandom(4).hex(), time.ticks_diff, link.send if link else print)
while True:
    ack = link.poll() if link else bool(stream.poll(0)) and sys.stdin.read(1) == "+"
    indicator.value(device.poll(time.ticks_ms(), not button.value(), bool(motion.value()), ack))
    time.sleep_ms(5)
