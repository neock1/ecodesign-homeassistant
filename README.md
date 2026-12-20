# EcoDesign Warmwasser-Wärmepumpe für Home Assistant

Custom Integration für EcoDesign-Brauchwasserwärmepumpen (z. B. ED300 KWL mit Steuerung VC200), angebunden über Modbus RTU und ein RS485-zu-Ethernet-Gateway (z. B. Waveshare RS485 to RJ45).

Die Integration wird komplett über die Oberfläche eingerichtet. `modbus.yaml`, Helfer, Template-Sensoren und Automationen sind nicht mehr nötig.

Die Registertabelle stammt aus Kapitel 9.5 „Modbus-Parameter“ des EcoDesign-Handbuchs. Verkabelung, Gateway-Einstellungen und die frühere YAML-Lösung sind bei [frankol/ecodesign-homeassistant](https://github.com/frankol/ecodesign-homeassistant) dokumentiert, mit Bildern zur Verdrahtung und zu den Waveshare-Einstellungen.

## Voraussetzungen

* RS485-zu-Ethernet-Gateway, an CN11 der Steuerung angeschlossen (Port 3 = B/Data−, Port 4 = A/Data+). Alternativ ein USB-RS485-Adapter mit [mbusd](docs/mbusd.md).
* Serielle Einstellungen am Gateway wie an der Wärmepumpe: 19200 Baud, 8 Datenbits, Parität Even, 1 Stoppbit (Wahlregler 5 Sekunden drücken, um die Werte abzulesen).
* Am Gerät muss `ModbusAllowWrite` = 1 sein, sonst sind nur Lesezugriffe möglich.
* Für die PV-Steuerung über Home Assistant muss der PV-Eingang der Wärmepumpe geschlossen sein (Drahtbrücke), siehe Doku von frankol.
* Home Assistant 2025.2 oder neuer (das eigene Icon wird ab 2026.3 angezeigt).

## Installation über HACS

1. HACS öffnen, oben rechts das Menü ⋮ und dann **Benutzerdefinierte Repositories**.
2. `https://github.com/neock1/ecodesign-homeassistant` eintragen, Typ **Integration**, hinzufügen.
3. „EcoDesign Warmwasser-Wärmepumpe“ installieren und Home Assistant neu starten.
4. **Einstellungen → Geräte & Dienste → Integration hinzufügen → EcoDesign**.

Manuell: den Ordner `custom_components/ecodesign` nach `/config/custom_components/` kopieren und neu starten.

## Einrichtung

| Feld | Bedeutung |
| --- | --- |
| Name | Gerätename in Home Assistant, davon leiten sich die Entitäts-IDs ab |
| Host / Port | IP des Gateways, Port meist 502 (bei mbusd z. B. 5020) |
| Modbus-Geräteadresse | An der Wärmepumpe eingestellte Adresse (bei frankol z. B. 3) |
| Abfrageintervall | Wie oft die Pumpe abgefragt wird, 10–600 s, voreingestellt 60 s |
| Protokoll | **Modbus TCP**, wenn das Gateway auf Modbus TCP umsetzt (Waveshare: Protokoll „Modbus TCP to RTU“). **RTU über TCP**, wenn das Gateway transparent arbeitet (Waveshare: „None“). Mit mbusd immer **Modbus TCP**, siehe [docs/mbusd.md](docs/mbusd.md). |

Unter **Konfigurieren** lassen sich das Abfrageintervall und der automatische Uhrabgleich einstellen, die Verbindungsdaten über **Neu konfigurieren**.

## Entitäten

**Warmwasserbereiter**: Ist-Temperatur, Solltemperatur, Betriebsart, Ein/Aus. Damit funktioniert die Standard-Thermostat- bzw. Water-Heater-Karte.

| Typ | Entitäten |
| --- | --- |
| Sensor | Warmwassertemperatur (T2), Verdampfertemperatur (T1), Lüfteransteuerung % (nur EC-Lüfter), Status (mit Attribut aller aktiven Zustände), verbleibende Ferientage, Alarmcode, Firmware, Abtauart (nur lesend), Abweichung Geräteuhr, Uhrzeit der Pumpe (deaktiviert) |
| Binärsensor | Kompressor, Heizstab, Kessel, Lüfter, Magnetventil, Relais Kondensator, Pressostat, PV-/Smart-Grid-Kontakt, Alarm |
| Auswahl | Betriebsart, PV-Modus, Wohnraumlüftung (KWL), Lüfterstufe Wärmepumpe (AC/EC automatisch), Ferien, Legionellenschutz, Lüftungspause, Display-Sprache (deaktiviert) |
| Zahl | Solltemperatur, PV-Solltemperatur WP / EL, Tmin 2. Wärmequelle, Frostschutz T2min, Tmin RL, Tmax, Abwesenheitstage, Legionellen-Intervall, EC-Lüfterstufen 1–3 (nur EC-Lüfter) |
| Schalter | Boost, Zeitprogramm, Anode (deaktiviert) |
| Zeit | Zeitprogramm Start, Zeitprogramm Ende |
| Taste | Geräteuhr stellen |

Die Integration liest den Lüftertyp der Pumpe (Parameter „VrntTyp“). Bei einem **AC-Lüfter** (z. B. ED 300 WTE) gibt es nur die Stufen Niedrig und Hoch; die EC-Lüfterstufen 1–3 und die Lüfteransteuerung werden dann nicht angelegt, und Wohnraumlüftung bzw. Lüfterstufe bieten nur Aus/Niedrig/Hoch an. Bei einem **EC-Lüfter** (KWL-Modelle) stehen alle Stufen zur Verfügung; die EC-Lüfterstufen legen fest, mit wie viel Prozent der Lüfter in Stufe 1, 2 und 3 läuft.

Die Abtauart wird nur angezeigt und lässt sich nicht ändern, weil das Handbuch ausdrücklich davon abrät („Bitte nicht verändern“).

## Uhrzeit der Wärmepumpe

Laut Anleitung hat die Uhr der Wärmepumpe keine Sommer-/Winterzeitumstellung und kann bis zu 1 Stunde im Jahr abweichen. Weil das Zeitprogramm nach dieser Uhr schaltet, verschiebt es sich sonst über das Jahr.

* Die Uhr der Pumpe wird nur **einmal pro Stunde** gelesen (alle anderen Werte im normalen Abfrageintervall). Nach dem Stellen wird sie sofort zur Kontrolle neu gelesen.
* **Abweichung Geräteuhr** (Diagnose) zeigt in Sekunden, wie weit die Uhr vor (+) oder nach (−) geht. Verglichen wird nur die Uhrzeit: Ein Datum lässt sich an der Pumpe nicht einstellen und steht meist auf einem beliebigen Wert.
* **Geräteuhr stellen** (Taste) schreibt die Ortszeit von Home Assistant in die Wärmepumpe, und zwar wie im Gerätemenü nur Stunde und Minute (Sekunden = 0). Dazu wartet sie bis zum nächsten Minutenwechsel, das Stellen dauert also bis zu einer Minute. Datum und Wochentag bleiben unverändert.
* **Automatisch:** Unter **Konfigurieren** „Geräteuhr automatisch stellen“ einschalten. Weicht die Uhr um mehr als die eingestellte Abweichung ab (Standard 60 s), wird sie beim nächsten stündlichen Lesen gestellt, höchstens einmal pro Tag. Nach einer Zeitumstellung kann es deshalb bis zu einem Tag dauern, bis die Uhr nachgezogen wird. Da Home Assistant die Ortszeit inklusive Sommerzeit kennt, wird die Zeitumstellung damit automatisch übernommen.

Wer es lieber selbst steuert, lässt die Option aus und drückt die Taste per Automation, zum Beispiel täglich um 03:30 Uhr (nach einer Zeitumstellung):

```yaml
alias: Wärmepumpe Uhr stellen
triggers:
  - trigger: time
    at: "03:30:00"
actions:
  - action: button.press
    target:
      entity_id: button.ecodesign_gerateuhr_stellen
```

Die Entitäts-ID hängt vom Gerätenamen ab und steht in den Entitätseinstellungen.

## Umstieg von der YAML-Lösung

1. `modbus:`-Eintrag (bzw. `modbus.yaml`), die EcoDesign-Template-Sensoren, die `WWWP_Set_*`-Automationen und die `input_select`-Helfer entfernen.
2. Neu starten, Integration wie oben einrichten.
3. Dashboards und eigene Automationen auf die neuen Entitäten umstellen.

Beide Lösungen gleichzeitig zu betreiben ist möglich, wenn das Gateway mehrere TCP-Verbindungen erlaubt, erzeugt aber doppelten Busverkehr.

## Hinweise

* Die Integration liest die Register blockweise. Lehnt ein Gerät einen Block ab, liest sie die Register automatisch einzeln.
* Die Abtauart-Werte folgen dem Handbuch (0 = Luft, 1 = Heißgas, 2 = Tmin RF).
* Diagnosedaten (Geräteseite → Diagnose herunterladen) enthalten alle Rohwerte der Register, hilfreich für Fehlermeldungen.

## Danksagung

Diese Integration baut auf der Arbeit von [frankol](https://github.com/frankol) auf. Sein Projekt [ecodesign-homeassistant](https://github.com/frankol/ecodesign-homeassistant) hat gezeigt, wie sich die EcoDesign-Wärmepumpe per Modbus in Home Assistant einbinden lässt. Von dort stammen die Doku zu Verkabelung und Gateway, die Bedeutung der Status-Bits und die praktischen Erfahrungen mit dem Gerät. Der Code der Integration ist neu geschrieben, die Registeradressen folgen dem EcoDesign-Handbuch.

## Entwicklung

```bash
pip install -r requirements_test.txt
pytest
```

Die Tests starten einen kleinen simulierten Modbus-TCP-Server mit der Registertabelle der Wärmepumpe.
