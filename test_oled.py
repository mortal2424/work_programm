#!/usr/bin/env python3
"""Test an external 128x64 I2C OLED at 0x3C (SSD1306 or SH1106).

Run with the project's virtualenv:
    .venv/bin/python test_oled.py
    .venv/bin/python test_oled.py --driver sh1106
"""
import argparse
from PIL import Image, ImageDraw
from luma.core.interface.serial import i2c
from luma.oled.device import ssd1306, sh1106

def main():
    parser = argparse.ArgumentParser(description="External OLED display test")
    parser.add_argument("--driver", choices=("ssd1306", "sh1106"), default="ssd1306")
    parser.add_argument("--port", type=int, default=1)
    parser.add_argument("--address", type=lambda s: int(s, 0), default=0x3C)
    args = parser.parse_args()

    serial = i2c(port=args.port, address=args.address)
    driver = {"ssd1306": ssd1306, "sh1106": sh1106}[args.driver]
    device = driver(serial, width=128, height=64)
    image = Image.new("1", (128, 64), 0)
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 127, 63), outline=255)
    draw.text((18, 14), "OLED TEST", fill=255)
    draw.text((18, 32), args.driver.upper(), fill=255)
    device.show()
    device.display(image)
    print(f"Test sent: {args.driver}, I2C bus {args.port}, address {args.address:#04x}")
    print("Check the display. Image remains until overwritten or power is removed.")

if __name__ == "__main__":
    main()
