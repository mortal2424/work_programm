#!/usr/bin/env python3
"""Standalone external OLED 0.96 monitor for Raspberry Pi Ubuntu (SSD1306 128x64)."""
import logging
import argparse
import os
import shutil
import socket
import subprocess
import time
from collections import deque
from datetime import datetime

import psutil
from PIL import ImageFont
from luma.core.interface.serial import i2c
from luma.core.render import canvas
from luma.oled.device import ssd1306

I2C_PORT, I2C_ADDRESS = 1, 0x3C
WIDTH, HEIGHT = 128, 64
REFRESH_INTERVAL, PAGE_INTERVAL = 1.0, 4.0
DISPLAY_ON_HOUR, DISPLAY_OFF_HOUR = 7, 22
WARN_TEMP, CRITICAL_TEMP = 75.0, 80.0
SERVICE_NAMES = ("ssh", "oled-monitor")
PAGES = ("CPU TEMP", "TEMP GRAPH", "CPU LOAD", "CPU CLOCK", "CPU CORES", "RAM", "SWAP", "ROOT DISK", "DISK SPEED", "IP ADDRESS", "NET SPEED", "NET TOTAL", "UPTIME", "SYS LOAD", "SERVICES", "CLOCK")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s: %(message)s")
FONT_PATHS = (
    '/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf',
    '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
)

def load_font(size):
    for path in FONT_PATHS:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            pass
    return ImageFont.load_default()

FONT_SMALL = load_font(10)
FONT_MEDIUM = load_font(13)
FONT_BIG = load_font(20)
FONT_HUGE = load_font(25)


def read_cpu_temp():
    try:
        with open('/sys/class/thermal/thermal_zone0/temp', encoding='ascii') as f:
            return float(f.read().strip()) / 1000
    except (OSError, ValueError):
        return None


def cpu_freq():
    try:
        freq = psutil.cpu_freq()
        return f"{freq.current:.0f}MHz" if freq else "N/A"
    except (OSError, AttributeError):
        return "N/A"


def fmt_bytes(n):
    n = float(n)
    for unit in ('B', 'K', 'M', 'G', 'T'):
        if abs(n) < 1024:
            return f"{n:.1f}{unit}"
        n /= 1024
    return f"{n:.1f}P"



def get_disk_io():
    """Return cumulative disk I/O counters, or None when unavailable."""
    try:
        return psutil.disk_io_counters()
    except (OSError, RuntimeError, ValueError):
        return None


def safe_disk_usage(path):
    """Return filesystem usage, or None when unavailable."""
    try:
        return psutil.disk_usage(path)
    except (OSError, ValueError):
        return None


def uptime():
    seconds = max(0, int(time.time() - psutil.boot_time()))
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    return f"{days}d {hours}h {rem // 60}m"


def network_interface():
    try:
        stats = psutil.net_if_stats()
        names = list(psutil.net_io_counters(pernic=True))
        for prefix in ('eth', 'end', 'enp', 'wlan', 'wlp'):
            for name in sorted(names):
                if name.startswith(prefix) and name in stats and stats[name].isup:
                    return name
        return next((name for name in sorted(names) if name != 'lo' and name in stats and stats[name].isup), None)
    except (OSError, ValueError):
        return None


def local_ip(interface):
    if interface:
        try:
            for addr in psutil.net_if_addrs().get(interface, []):
                if addr.family == socket.AF_INET and not addr.address.startswith('169.254.'):
                    return addr.address
        except (OSError, ValueError):
            pass
    return "No IPv4"


def service_status(name):
    try:
        result = subprocess.run(
            ['/usr/bin/systemctl', 'is-active', name],
            capture_output=True, text=True, timeout=1.5, check=False
        )
        return 'ON' if result.stdout.strip() == 'active' else 'OFF'
    except (OSError, subprocess.TimeoutExpired):
        return 'N/A'


def put(draw, x, y, value, font=FONT_MEDIUM):
    draw.text((x, y), str(value), font=font, fill='white')


def fit(draw, value, y, preferred=FONT_BIG):
    """Use the largest available font that fits the 128px screen."""
    value = str(value)
    for f in (preferred, FONT_BIG, FONT_MEDIUM, FONT_SMALL):
        if draw.textbbox((0, 0), value, font=f)[2] <= WIDTH - 2:
            put(draw, 1, y, value, f)
            return
    put(draw, 1, y, value[:20], FONT_SMALL)


def header(draw, title, page):
    put(draw, 1, 0, title, FONT_SMALL)
    count = f'{page + 1}/{len(PAGES)}'
    bbox = draw.textbbox((0, 0), count, font=FONT_SMALL)
    put(draw, WIDTH - (bbox[2] - bbox[0]) - 1, 0, count, FONT_SMALL)
    draw.line((0, 13, 127, 13), fill='white')


def small(draw, value, y=49):
    fit(draw, value, y, FONT_MEDIUM)


def bar(draw, value, y=54):
    value = max(0, min(100, float(value)))
    draw.rectangle((0, y, 127, y + 8), outline='white')
    fill = round(value * 124 / 100)
    if fill:
        draw.rectangle((2, y + 2, 1 + fill, y + 6), fill='white')


def graph(draw, history, lower, upper):
    draw.rectangle((0, 18, 127, 63), outline='white')
    values = list(history)[-126:]
    if len(values) > 1:
        points = []
        for i, value in enumerate(values):
            ratio = max(0, min(1, (value - lower) / (upper - lower)))
            points.append((1 + i, 62 - int(ratio * 42)))
        draw.line(points, fill='white', width=1)


def draw_page(draw, page, data):
    header(draw, PAGES[page], page)
    if page == 0:
        fit(draw, data['temp_str'], 18, FONT_HUGE)
        small(draw, f"MAX {data['max_temp_str']}")
    elif page == 1:
        graph(draw, data['temp_history'], 20, 85)
    elif page == 2:
        fit(draw, f"{data['cpu']:.0f}%", 18, FONT_HUGE)
        bar(draw, data['cpu'])
    elif page == 3:
        fit(draw, data['freq'], 19, FONT_HUGE)
        small(draw, 'CPU FREQUENCY')
    elif page == 4:
        cores = data['cores']
        for i in range(min(4, len(cores))):
            y = 17 + i * 12
            put(draw, 1, y, f'C{i} {cores[i]:.0f}%', FONT_SMALL)
            draw.rectangle((56, y + 2, 127, y + 9), outline='white')
            w = round(max(0, min(100, cores[i])) * 69 / 100)
            if w:
                draw.rectangle((58, y + 4, 57 + w, y + 7), fill='white')
    elif page == 5:
        fit(draw, f"{data['ram'].percent:.0f}%", 17, FONT_HUGE)
        small(draw, f"FREE {fmt_bytes(data['ram'].available)}", 44)
    elif page == 6:
        fit(draw, f"{data['swap'].percent:.0f}%", 17, FONT_HUGE)
        small(draw, f"USED {fmt_bytes(data['swap'].used)}", 44)
    elif page == 7:
        disk = data['disk']
        fit(draw, f'{disk.percent:.0f}%' if disk else 'N/A', 17, FONT_HUGE)
        small(draw, f'FREE {fmt_bytes(disk.free)}' if disk else 'DISK N/A', 44)
    elif page == 8:
        fit(draw, f"R {fmt_bytes(data['disk_read'])}/s", 17, FONT_MEDIUM)
        fit(draw, f"W {fmt_bytes(data['disk_write'])}/s", 38, FONT_MEDIUM)
    elif page == 9:
        fit(draw, data['ip'], 21, FONT_BIG)
        small(draw, data['interface'] or 'NO INTERFACE')
    elif page == 10:
        fit(draw, f"RX {fmt_bytes(data['rx'])}/s", 17, FONT_MEDIUM)
        fit(draw, f"TX {fmt_bytes(data['tx'])}/s", 38, FONT_MEDIUM)
    elif page == 11:
        fit(draw, f"RX {fmt_bytes(data['rx_total'])}", 18, FONT_BIG)
        small(draw, data['interface'] or 'NO INTERFACE')
    elif page == 12:
        fit(draw, data['uptime'], 20, FONT_BIG)
        small(draw, 'SINCE BOOT')
    elif page == 13:
        fit(draw, f"{data['load'][0]:.2f} / {data['load'][1]:.2f}", 18, FONT_BIG)
        small(draw, f"PROCESSES {data['processes']}")
    elif page == 14:
        fit(draw, f"SSH {data['services'].get('ssh', 'N/A')}", 17, FONT_BIG)
        small(draw, f"OLED {data['services'].get('oled-monitor', 'N/A')}", 43)
    else:
        now = datetime.now()
        fit(draw, now.strftime('%H:%M'), 18, FONT_HUGE)
        small(draw, now.strftime('%d.%m.%Y'))


def display_should_be_on():
    hour = datetime.now().hour
    return DISPLAY_ON_HOUR <= hour < DISPLAY_OFF_HOUR


def main():
    parser = argparse.ArgumentParser(description="External OLED monitor")
    parser.add_argument("--always-on", action="store_true", help="Ignore 22:00-07:00 display-off schedule")
    args = parser.parse_args()
    serial = i2c(port=I2C_PORT, address=I2C_ADDRESS)
    device = ssd1306(serial, width=WIDTH, height=HEIGHT)
    # Match the diagnostic script: explicitly wake the external display.
    device.show()
    logging.info("OLED initialized; always-on=%s; local time=%s", args.always_on, datetime.now().isoformat(timespec="seconds"))
    cpu_history = deque(maxlen=126)
    temp_history = deque(maxlen=126)
    psutil.cpu_percent(interval=None)
    psutil.cpu_percent(interval=None, percpu=True)
    page, max_temp = 0, None
    last_page_change = time.monotonic()
    previous_sample = time.monotonic()
    previous_net = None
    previous_io = None
    interface = None
    ip = 'No IPv4'
    services = {}
    last_slow_update = 0.0
    display_enabled = True
    try:
        logging.info('External OLED System Monitor started')
        while True:
            start = time.monotonic()
            temp = read_cpu_temp()
            if temp is not None:
                max_temp = temp if max_temp is None else max(max_temp, temp)
            warning = temp is not None and temp >= WARN_TEMP
            critical = temp is not None and temp >= CRITICAL_TEMP
            should_show = args.always_on or display_should_be_on() or warning
            if not should_show:
                if display_enabled:
                    device.hide()
                    display_enabled = False
                    logging.info('OLED hidden (night schedule)')
                time.sleep(10)
                previous_net = previous_io = None
                previous_sample = time.monotonic()
                continue
            if not display_enabled:
                device.show()
                display_enabled = True
                last_page_change = start
                previous_net = previous_io = None
                previous_sample = start
                logging.info('OLED shown')
            if start - last_slow_update >= 30 or last_slow_update == 0:
                new_interface = network_interface()
                if new_interface != interface:
                    previous_net = None
                interface = new_interface
                ip = local_ip(interface)
                services = {name: service_status(name) for name in SERVICE_NAMES}
                last_slow_update = start
            elapsed = max(start - previous_sample, 0.001)
            nets = psutil.net_io_counters(pernic=True)
            current_net = nets.get(interface)
            rx = tx = 0.0
            if current_net is not None and previous_net is not None:
                rx = max(0, current_net.bytes_recv - previous_net.bytes_recv) / elapsed
                tx = max(0, current_net.bytes_sent - previous_net.bytes_sent) / elapsed
            previous_net = current_net
            current_io = get_disk_io()
            disk_read = disk_write = 0.0
            if current_io is not None and previous_io is not None:
                disk_read = max(0, current_io.read_bytes - previous_io.read_bytes) / elapsed
                disk_write = max(0, current_io.write_bytes - previous_io.write_bytes) / elapsed
            previous_io = current_io
            previous_sample = start
            cpu = psutil.cpu_percent(interval=None)
            cores = psutil.cpu_percent(interval=None, percpu=True)
            cpu_history.append(cpu)
            temp_history.append(temp if temp is not None else 20)
            ram = psutil.virtual_memory()
            swap = psutil.swap_memory()
            disk = safe_disk_usage('/')
            load = os.getloadavg()
            data = {
                'cpu': cpu, 'cores': cores, 'freq': cpu_freq(),
                'temp_str': f'{temp:.1f}C' if temp is not None else 'N/A',
                'max_temp_str': f'{max_temp:.0f}C' if max_temp is not None else 'N/A',
                'temp_history': temp_history, 'ram': ram, 'swap': swap,
                'disk': disk, 'uptime': uptime(), 'disk_read': disk_read,
                'disk_write': disk_write, 'ssd_temp': 'N/A',
                'processes': len(psutil.pids()), 'interface': interface,
                'ip': ip, 'rx': rx, 'tx': tx,
                'rx_total': current_net.bytes_recv if current_net else 0,
                'services': services, 'load': load,
            }
            if start - last_page_change >= PAGE_INTERVAL:
                page = (page + 1) % len(PAGES)
                last_page_change = start
            with canvas(device) as draw:
                if warning:
                    put(draw, 0, 0, 'CRITICAL TEMP' if critical else 'HIGH TEMP', FONT_MEDIUM)
                    draw.line((0, 15, 127, 15), fill='white')
                    fit(draw, f'{temp:.1f} C', 19, FONT_HUGE)
                    put(draw, 0, 52, 'CHECK COOLING', FONT_SMALL)
                else:
                    draw_page(draw, page, data)
            time.sleep(max(0, REFRESH_INTERVAL - (time.monotonic() - start)))
    finally:
        device.clear()
        device.hide()


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        logging.info('OLED monitor stopped')
