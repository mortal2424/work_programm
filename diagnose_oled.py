#!/usr/bin/env python3
"""OLED diagnostic patterns for 128x64 I2C displays at 0x3c.
Run with the project virtualenv, with the main monitor stopped.
"""
import argparse
import time
from PIL import Image, ImageDraw
from luma.core.interface.serial import i2c
from luma.oled.device import ssd1306, sh1106

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--driver", choices=["ssd1306", "sh1106"], default="ssd1306")
    p.add_argument("--port", type=int, default=1)
    p.add_argument("--address", type=lambda x: int(x, 0), default=0x3c)
    args = p.parse_args()
    device = {"ssd1306": ssd1306, "sh1106": sh1106}[args.driver](
        i2c(port=args.port, address=args.address), width=128, height=64)
    device.show()
    patterns = []
    patterns.append(("ALL PIXELS ON", Image.new("1", (128, 64), 1)))
    patterns.append(("ALL PIXELS OFF", Image.new("1", (128, 64), 0)))
    im = Image.new("1", (128, 64), 0)
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, 127, 63), outline=1)
    d.line((0, 0, 127, 63), fill=1)
    d.line((127, 0, 0, 63), fill=1)
    d.text((30, 27), "OLED TEST", fill=1)
    patterns.append(("LINES AND TEXT", im))
    for name, im in patterns:
        print(f"{args.driver}: {name} (5 seconds)", flush=True)
        device.display(im)
        time.sleep(5)
    print("Done. Last image remains on display until overwritten or power removed.")

if __name__ == "__main__":
    main()
