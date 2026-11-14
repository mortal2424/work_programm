# Рабочие программы

## OLED-монитор для Raspberry Pi Compute Module 4

Скрипт [monitor_v5_1_RPI.py](monitor_v5_1_RPI.py) выводит температуру и нагрузку процессора, использование памяти и диска, IP-адрес, сетевую статистику и время работы на OLED-дисплей 0,96″. Он рассчитан на четырёхконтактный модуль **SSD1306 128×64 с интерфейсом I²C**.

### 1. Подключение дисплея

Перед подключением выключите Raspberry Pi и отсоедините питание. Номера в таблице относятся к физическим контактам стандартного 40-контактного разъёма GPIO на CM4 IO Board. Если используется другая плата-носитель CM4, сверьтесь с её схемой и найдите линии GPIO2 (SDA) и GPIO3 (SCL). Подключайте провода по маркировке на модуле: порядок контактов зависит от модели дисплея.

| Контакт OLED | Сигнал Raspberry Pi | Физический контакт GPIO |
| --- | --- | --- |
| VCC | 3,3 В | 1 |
| GND | Земля | 6 |
| SDA | GPIO2 / SDA1 | 3 |
| SCL | GPIO3 / SCL1 | 5 |

Схема разъёма приведена в [документации CM4 IO Board](https://pip-assets.raspberrypi.com/categories/756-raspberry-pi-compute-module-4-io-board/documents/RP-008172-DS-1-cm4io-datasheet.pdf).

### 2. Включение I²C в Raspberry Pi OS

Откройте `sudo raspi-config`, выберите **Interface Options → I2C → Yes** и перезагрузите Raspberry Pi. [Документация Raspberry Pi по настройке I²C](https://www.raspberrypi.com/documentation/computers/configuration.html#enable-i2c).

После перезагрузки установите зависимости и проверьте, виден ли дисплей на шине:

```bash
sudo apt update
sudo apt install -y git python3-venv i2c-tools fonts-dejavu-core
sudo i2cdetect -y 1
```

Для настроек скрипта по умолчанию в таблице должен появиться адрес `3c`. Если дисплей обнаружен по адресу `3d`, измените `I2C_ADDRESS` на `0x3D` в скрипте. Если адреса нет, проверьте питание и подключение SDA и SCL. Если отсутствует сама шина `/dev/i2c-1`, проверьте настройки I²C и перезагрузку.

### 3. Установка и пробный запуск

```bash
git clone https://github.com/mortal2424/work_programm.git ~/work_programm
cd ~/work_programm
python3 -m venv .venv
.venv/bin/python -m pip install psutil Pillow luma.oled
```

Если репозиторий уже скачан, перейдите в его каталог и начните с создания виртуального окружения. Если проверка шины показала `3d`, поправьте адрес в скачанном скрипте перед запуском.

Для доступа к I²C добавьте своего пользователя в группу `i2c`, затем выйдите из сеанса и войдите снова:

```bash
sudo usermod -aG i2c "$(id -un)"
```

Из каталога репозитория запустите монитор:

```bash
.venv/bin/python monitor_v5_1_RPI.py
```

Страницы сменяются каждые 4 секунды. По местному времени Raspberry Pi дисплей работает с 07:00 до 22:00. Вне этого интервала экран гаснет и включается при температуре от 75 °C. Для проверки ночью можно временно задать `DISPLAY_ON_HOUR = 0` и `DISPLAY_OFF_HOUR = 24`. Для остановки нажмите **Ctrl+C**.

### 4. Автозапуск через systemd

Остановите пробный запуск и выполните следующие команды из каталога репозитория под тем же пользователем. В файл службы подставятся имя этого пользователя и абсолютный путь к каталогу.

```bash
sudo tee /etc/systemd/system/oled-monitor.service >/dev/null <<EOF_SERVICE
[Unit]
Description=OLED System Monitor

[Service]
User=$(id -un)
ExecStart="$(pwd)/.venv/bin/python" "$(pwd)/monitor_v5_1_RPI.py"
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF_SERVICE

sudo systemctl daemon-reload
sudo systemctl enable --now oled-monitor.service
systemctl status oled-monitor.service
```

Чтобы посмотреть журнал службы, выполните `sudo journalctl -u oled-monitor.service -n 50`. После изменения настроек скрипта перезапустите службу командой `sudo systemctl restart oled-monitor.service`.
