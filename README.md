# Zählerstand Maschine

Web-App zur Erfassung und Auswertung von Zählerständen und Tankfüllständen im Heimnetz. Läuft als Standalone-Flask-App im LXC-Container, ohne Cloud-Anbindung.

![Python](https://img.shields.io/badge/Python-3.11-blue) ![Flask](https://img.shields.io/badge/Flask-3.1-green) ![Bootstrap](https://img.shields.io/badge/Bootstrap-5.3-purple)

## Features

### Zähler
- Beliebige Zähler anlegen (Wasser, Strom, Betriebsstunden, …)
- **Zwei-Tarif-Modus** (HT/NT) für Stromzähler mit Haupt- und Nebentarif
- Verlauf mit automatischer Verbrauchsberechnung (auch bei nachträglichen Einträgen korrekt)
- Diagramme: täglich / wöchentlich / monatlich via Chart.js
- Dashboard mit letztem Stand und Monatsverbrauch

### Tanks
- Tanks mit Geometrie (zylindrisch oder eckig/Quader) anlegen
- Liter/cm automatisch aus Abmessungen berechnet
- Füllstand-Prozentanzeige mit Farbbalken
- Optional: Kopplung mit Betriebsstunden-Zähler → berechnet Liter/Stunde Verbrauch

### Home Assistant Integration
- REST-API für alle Zähler und Tanks (GET + POST)
- Sensor-Entity aus HA direkt als Messwert übernehmen
- Zwei Sensor-Modi für Tanks:
  - **Füllstand direkt** – Sensor misst Füllhöhe (z.B. mm oder m → cm per Faktor)
  - **Abstand von oben** – Ultraschall-Sensor von oben (z.B. Heizöltank)
- **„Aus HA" Button** auf den Eintragen-Seiten: Feld automatisch befüllen, dann manuell prüfen und speichern
- Verbindungstest und Direktabruf auf der HA-Integrationsseite

## Stack

| Komponente | Version |
|-----------|---------|
| Python | 3.11 |
| Flask | 3.1.0 |
| SQLAlchemy | 2.0.36 |
| gunicorn | 23.0.0 |
| Bootstrap | 5.3.3 (CDN) |
| Chart.js | (CDN) |
| Datenbank | SQLite |

## Installation

### Voraussetzungen
- Debian/Ubuntu LXC oder VM
- Python 3.11+

### Setup

```bash
# Benutzer und Verzeichnis
useradd -r -s /bin/false zaehler
mkdir -p /opt/zaehler
cd /opt/zaehler

# Code
git clone https://github.com/WtalPepi1985/zaehlerstand.git .

# Virtualenv + Abhängigkeiten
python3 -m venv venv
venv/bin/pip install -r requirements.txt
```

### systemd Service

```ini
# /etc/systemd/system/zaehler.service
[Unit]
Description=Zaehlerstand Maschine
After=network.target

[Service]
User=zaehler
WorkingDirectory=/opt/zaehler
ExecStart=/opt/zaehler/venv/bin/gunicorn --workers 2 --bind 0.0.0.0:5000 --timeout 30 "app:create_app()"
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

```bash
systemctl daemon-reload
systemctl enable --now zaehler
```

Die App ist dann erreichbar unter `http://<IP>:5000`.

Beim ersten Start werden drei Default-Zähler angelegt (Warmwasser, Strom, Betriebsstunden). DB-Migrationen laufen automatisch beim App-Start.

## Dateistruktur

```
/opt/zaehler/
├── app.py              # Flask App + alle Routes + REST-API
├── models.py           # SQLAlchemy Models (Zaehler, Ablesung, Tank, TankAblesung)
├── config.py           # Konfiguration (DB-Pfad, Secret Key)
├── requirements.txt
├── ha_config.json      # HA-Verbindung (URL + Token) – nicht im Repo
├── zaehler.db          # SQLite-Datenbank
├── venv/
├── templates/
│   ├── base.html
│   ├── dashboard.html
│   ├── eingabe.html        # Zählerstand eintragen
│   ├── verlauf.html        # Verlauf + Verbrauch
│   ├── diagramme.html      # Chart.js Diagramme
│   ├── einstellungen.html  # Zähler-Verwaltung
│   ├── zaehler_form.html
│   ├── tanks.html          # Tank-Übersicht
│   ├── tank_eintragen.html # Tankstand eintragen
│   ├── tank_verlauf.html
│   ├── tank_form.html      # Tank anlegen/bearbeiten
│   └── ha_integration.html # HA-Integrationsseite
└── static/
    └── css/custom.css
```

## REST-API

Basis-URL: `http://<IP>:5000/api/`

### Zähler

| Methode | Endpoint | Beschreibung |
|---------|----------|-------------|
| `GET` | `/api/zaehler` | Alle aktiven Zähler mit letztem Stand |
| `GET` | `/api/zaehler/<id>` | Einzelner Zähler |
| `POST` | `/api/zaehler/<id>/eintragen` | Neuen Stand einschreiben |

**POST Body – Einfachzähler:**
```json
{ "wert": 12345.6, "datum": "2026-05-31", "notiz": "optional" }
```

**POST Body – Zwei-Tarif:**
```json
{ "wert_ht": 8000.0, "wert_nt": 4345.6 }
```

### Tanks

| Methode | Endpoint | Beschreibung |
|---------|----------|-------------|
| `GET` | `/api/tanks` | Alle aktiven Tanks mit letztem Stand |
| `GET` | `/api/tanks/<id>` | Einzelner Tank |
| `POST` | `/api/tanks/<id>/eintragen` | Neuen Füllstand einschreiben |

**POST Body:**
```json
{ "wert": 88.0 }
```

Der Wert wird per konfiguriertem `sensor_modus` und `umrechnungsfaktor` in cm umgerechnet:
- `fuellstand`: `fuellstand_cm = wert × faktor`
- `abstand`: `fuellstand_cm = tankhöhe_cm − wert × faktor`

### Beispiel-Antwort GET `/api/tanks/1`

```json
{
  "id": 1,
  "name": "Heizöltank",
  "kapazitaet_liter": 3000.0,
  "fuellstand_prozent": 58.7,
  "sensor_einheit": "m",
  "sensor_modus": "fuellstand",
  "umrechnungsfaktor": 100.0,
  "letzter_stand": {
    "datum": "2026-05-31",
    "fuellstand_cm": 88.0,
    "fuellstand_liter": 1760.0
  }
}
```

## Home Assistant Integration

### 1. Verbindung einrichten

Unter `http://<IP>:5000/ha-integration` HA-URL und Long-Lived Access Token eintragen.

Token erstellen: HA → Profil → Langlebige Zugriffstoken

### 2. Entity pro Tank/Zähler zuweisen

Auf der gleichen Seite je Zähler/Tank die passende HA-Entity eintragen, z.B. `sensor.heizoltank_tank_abstand_mm`.

**Umrechnungsfaktor je nach Sensoreinheit:**

| Sensor liefert | Modus | Faktor |
|---------------|-------|--------|
| Millimeter (mm) | fuellstand oder abstand | `0.1` |
| Meter (m) | fuellstand oder abstand | `100` |
| Zentimeter (cm) | fuellstand oder abstand | `1` |

### 3. Wert aus HA in HA pushen (rest_command)

```yaml
# configuration.yaml
rest_command:
  heizoltank_eintragen:
    url: "http://10.10.4.50:5000/api/tanks/1/eintragen"
    method: post
    content_type: application/json
    payload: '{"wert": {{ states("sensor.heizoltank_tank_abstand_mm") }}'
```

### 4. Aktuellen Stand in HA als Sensor einlesen

```yaml
# configuration.yaml
sensor:
  - platform: rest
    name: Heizöltank Füllstand
    resource: http://10.10.4.50:5000/api/tanks/1
    value_template: "{{ value_json.letzter_stand.fuellstand_liter }}"
    unit_of_measurement: L
    scan_interval: 3600
```

## Datenmodell

```
Zaehler          Ablesung
───────          ────────
id               id
name             zaehler_id ──→ Zaehler.id
einheit          wert
farbe            datum
icon             tarif (HT/NT/null)
aktiv            notiz
hat_tarife
ha_entity        Tank             TankAblesung
ha_entity_ht     ────             ────────────
ha_entity_nt     id               id
                 name             tank_id ──→ Tank.id
                 typ              fuellstand_cm
                 liter_pro_cm     fuellstand_liter
                 kapazitaet_liter betriebsstunden
                 sensor_modus     datum
                 umrechnungs-     notiz
                   faktor
                 ha_entity
```

## Changelog

### v0.2.0
- REST-API für alle Zähler und Tanks
- Home Assistant Integration (Verbindungskonfiguration, Entity-Zuweisung, Abruf)
- Sensor-Konfiguration pro Tank (Einheit, Modus, Umrechnungsfaktor)
- „Aus HA" Button auf Eintragen-Seiten
- HA-Integrationsseite mit Wert-Test und Direktspeicherung

### v0.1.0
- Zähler mit Verlauf, Verbrauch und Diagrammen
- Zwei-Tarif-Modus (HT/NT)
- Tanks mit Geometrieberechnung und Betriebsstunden-Kopplung
- Dashboard, Einstellungen, mobiles Layout
