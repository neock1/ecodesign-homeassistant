# Anbindung über mbusd und USB-RS485-Adapter

Statt eines Ethernet-Gateways (z. B. Waveshare) kann ein günstiger USB-RS485-Adapter an einem Linux-Rechner genutzt werden, zum Beispiel an einem Raspberry Pi oder direkt am Home-Assistant-Server. [mbusd](https://github.com/3cky/mbusd) stellt den RS485-Bus dann als Modbus-TCP-Gateway im Netzwerk bereit. Die Integration spricht mbusd ganz normal über **Modbus TCP** an.

```
EcoDesign (CN11, RS485)  ──  USB-RS485-Adapter  ──  mbusd  ──(Modbus TCP, Port 5020)──  Home Assistant
```

## 1. Verkabelung

* Steuerung CN11, Port 4 (A / Data+) an **A/D+** des Adapters.
* Steuerung CN11, Port 3 (B / Data−) an **B/D−** des Adapters.
* Bei langen Leitungen an beiden Busenden je 120 Ω zwischen A und B.

## 2. Einstellungen an der Wärmepumpe

Wahlregler 5 Sekunden drücken, dann im Modbus-Menü prüfen:

| Parameter | Wert |
| --- | --- |
| ModbusAdresse | z. B. 3 (wird in Home Assistant als „Modbus-Geräteadresse“ eingetragen) |
| ModbusBaudrate | 19200 |
| Modbus Parität | Even |
| ModbusAllowWrite | 1, sonst kann Home Assistant nichts schreiben |

## 3. mbusd installieren

mbusd ist in vielen Distributionen nicht paketiert und wird aus den Quellen gebaut:

```bash
sudo apt install build-essential cmake git
git clone https://github.com/3cky/mbusd.git
cd mbusd && mkdir build && cd build
cmake -DCMAKE_INSTALL_PREFIX=/usr ..
make && sudo make install
```

Alternativ gibt es ein Docker-Image `3cky/mbusd` (siehe unten).

## 4. Konfiguration

Den Adapter über seinen stabilen Pfad unter `/dev/serial/by-id/` ansprechen. `/dev/ttyUSB0` kann sich nach einem Neustart ändern:

```bash
ls -l /dev/serial/by-id/
```

`/etc/mbusd/mbusd.conf`:

```ini
# Logging: 0 = nur Fehler, 1 = Warnungen, 2 = Informationen
loglevel = 2
logfile = /var/log/mbusd.log

########## Serielle Schnittstelle ##########
# Pfad aus /dev/serial/by-id/ (hier ein CH340-Adapter)
device = /dev/serial/by-id/usb-1a86_USB2.0-Ser_-if00-port0
speed = 19200
# 8 Datenbits, Parität Even, 1 Stoppbit, passend zur Wärmepumpe
mode = 8e1
# Richtungsumschaltung: "addc" für Adapter, die das selbst erledigen (die meisten USB-Adapter)
trx_control = addc

########## TCP ##########
address = 0.0.0.0
# Ports unter 1024 (z. B. 502) brauchen root-Rechte, daher 5020
port = 5020
maxconn = 32
timeout = 60

########## Anfragen ##########
retries = 3
pause = 100
wait = 500
replyonbroadcast = no
```

## 5. Als Dienst starten

Eine einfache systemd-Unit `/etc/systemd/system/mbusd.service`:

```ini
[Unit]
Description=Modbus TCP zu RTU Gateway (EcoDesign)
After=network-online.target
Wants=network-online.target

[Service]
ExecStart=/usr/bin/mbusd -d -c /etc/mbusd/mbusd.conf
Restart=on-failure
RestartSec=2

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now mbusd
sudo systemctl status mbusd
```

Wer statt dessen die mitgelieferte Unit `mbusd@.service` nutzt: Sie erwartet die Konfiguration unter `/etc/mbusd/mbusd-<Instanz>.conf` und übergibt den Port per `-p`. Mit einem `by-id`-Pfad ist die eigene Unit oben einfacher.

### Docker

```bash
docker run -d --restart unless-stopped --privileged \
  --name mbusd \
  -p 5020:5020 \
  -v /dev:/dev \
  -v /etc/mbusd/mbusd.conf:/etc/mbusd.conf \
  3cky/mbusd:latest
```

## 6. Integration einrichten

In Home Assistant unter **Einstellungen → Geräte & Dienste → Integration hinzufügen → EcoDesign**:

| Feld | Wert |
| --- | --- |
| Host | IP des Rechners mit mbusd (auch wenn es der HA-Rechner selbst ist, die LAN-IP verwenden) |
| Port | `5020`, also der Wert von `port` aus der mbusd.conf |
| Modbus-Geräteadresse | die ModbusAdresse der Wärmepumpe, z. B. 3 |
| Protokoll | **Modbus TCP**, nicht „RTU über TCP“ |

## Fehlersuche

* **Integration meldet „antwortet nicht“:** Port und Protokoll prüfen. Danach mit `tail -f /var/log/mbusd.log` beobachten, ob Anfragen ankommen.
* **Anfragen kommen an, aber es gibt Timeouts auf dem Bus:** Geräteadresse, Baudrate und Parität prüfen, A und B testweise tauschen.
* **Schreiben schlägt fehl:** `ModbusAllowWrite` an der Wärmepumpe auf 1 setzen.
* **Mehr Details in Home Assistant:** in der `configuration.yaml` eintragen:

  ```yaml
  logger:
    default: warning
    logs:
      custom_components.ecodesign: debug
      pymodbus: debug
  ```
