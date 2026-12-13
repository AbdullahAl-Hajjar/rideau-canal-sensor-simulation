# Rideau Canal Sensor Simulation

Simulated IoT ice sensors for the **Rideau Canal Skateway real-time monitoring system** (CST8916 final
project, Abdullah Al-Hajjar). Main documentation:
[rideau-canal-monitoring](https://github.com/AbdullahAl-Hajjar/rideau-canal-monitoring).

## 1. Overview

The simulator plays the role of three sensors installed on the canal, one at each monitored location:

| Location | IoT Hub device ID | Typical conditions (baseline) |
| --- | --- | --- |
| Dow's Lake | `sensor-dows-lake` | 33 cm ice, −6 °C surface: usually **Safe** |
| Fifth Avenue | `sensor-fifth-avenue` | 29 cm ice, −2.5 °C surface: usually **Caution** |
| NAC | `sensor-nac` | 25.5 cm ice, −0.5 °C surface: around the **Caution/Unsafe** line |

Every **10 seconds** each sensor measures and sends one JSON message to **Azure IoT Hub** with its own
device connection string:

* ice thickness (cm)
* surface temperature (°C)
* snow accumulation (cm)
* external (air) temperature (°C)

Values follow a mean-reverting random walk around each location's baseline. Readings change gradually
from one message to the next, like real ice, and don't drift off to impossible values. The baselines
were chosen so the three locations show different safety states on the dashboard.

**Technologies:**
* Python 3.10+
* [Azure IoT Device SDK for Python](https://github.com/Azure/azure-iot-sdk-python) (`azure-iot-device`, async client)
* `python-dotenv`

## 2. Prerequisites

* Python 3.10 or newer
* An Azure IoT Hub (the free F1 tier is enough: 8,000 messages/day; this simulator sends 25,920/day
  if left running, so run it for demos and testing, not 24/7)
* Three devices registered in the hub: `sensor-dows-lake`, `sensor-fifth-avenue`, `sensor-nac`

```bash
az iot hub device-identity create -n <hub-name> -d sensor-dows-lake
az iot hub device-identity create -n <hub-name> -d sensor-fifth-avenue
az iot hub device-identity create -n <hub-name> -d sensor-nac
```

## 3. Installation

```bash
git clone https://github.com/AbdullahAl-Hajjar/rideau-canal-sensor-simulation.git
cd rideau-canal-sensor-simulation
python -m venv .venv
.venv\Scripts\activate          # Windows  (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
```

## 4. Configuration

1. Copy `.env.example` to `.env`.
2. Put each device's **primary connection string** into `.env`. Get it from the portal (IoT Hub →
   Devices → device → *Primary connection string*) or with the CLI:
   ```bash
   az iot hub device-identity connection-string show -n <hub-name> -d sensor-nac -o tsv
   ```
3. Optionally, edit [`config/sensor_config.json`](config/sensor_config.json) to change the send interval,
   device IDs or each location's baseline values.

`.env` is in `.gitignore`. Connection strings are secrets and must never be committed.

## 5. Usage

```bash
python sensor_simulator.py                 # run until Ctrl+C
python sensor_simulator.py --minutes 30    # run for 30 minutes, then stop
python sensor_simulator.py --dry-run       # print readings without sending (no Azure needed)
python -m unittest -v                      # unit tests
```

Sample console output:

```
Sending a reading from 3 sensors every 10 s. Press Ctrl+C to stop.
[2026-12-13T03:07:11.193Z] Dow's Lake   sent #1: ice 33.2 cm, surface -6.33 °C
[2026-12-13T03:07:11.432Z] Fifth Avenue sent #1: ice 29.26 cm, surface -2.65 °C
[2026-12-13T03:07:11.496Z] NAC          sent #1: ice 25.33 cm, surface -0.55 °C
```

To check the messages arrive, watch them in IoT Hub:

```bash
az iot hub monitor-events -n <hub-name> --properties anno
```

## 6. Code structure

| File | Purpose |
| --- | --- |
| `sensor_simulator.py` | The simulator |
| `config/sensor_config.json` | Send interval, locations, device IDs, which `.env` variable holds each connection string, and baseline values |
| `test_sensor_simulator.py` | Unit tests: message fields and format, physical limits, configuration |
| `.env.example` | Template for the three connection strings |

Key parts of `sensor_simulator.py`:

* **`Sensor` class:** holds one sensor's current values. `next_reading()` moves each value by a small
  random step (`STEP`), pulls it 5% back toward the baseline (`PULL`), clamps it to physical `LIMITS`,
  and returns the JSON message.
* **`run_sensor()`:** connects one `IoTHubDeviceClient`, then sends a reading every 10 seconds until
  told to stop. It marks each message `application/json` / `utf-8`, so IoT Hub and Stream Analytics
  read the body as JSON.
* **`main()`:** loads the configuration and `.env`, and runs the three sensors concurrently with
  `asyncio.gather`. It handles `--minutes` and Ctrl+C for a clean shutdown, and prints the number of
  messages sent.

## 7. Sensor data format

Each message body is one JSON object:

| Field | Type | Description |
| --- | --- | --- |
| `deviceId` | string | IoT Hub device ID, e.g. `sensor-nac` |
| `location` | string | `Dow's Lake`, `Fifth Avenue` or `NAC` |
| `timestamp` | string (ISO 8601, UTC) | When the reading was taken. Stream Analytics uses it as the event time. |
| `iceThickness` | number (cm) | Ice thickness |
| `surfaceTemperature` | number (°C) | Ice surface temperature |
| `snowAccumulation` | number (cm) | Snow on the ice |
| `externalTemperature` | number (°C) | Air temperature |

Example:

```json
{
  "deviceId": "sensor-fifth-avenue",
  "location": "Fifth Avenue",
  "timestamp": "2026-12-13T03:10:04.342Z",
  "iceThickness": 29.14,
  "surfaceTemperature": -1.9,
  "snowAccumulation": 7.61,
  "externalTemperature": -8.02
}
```

## 8. Troubleshooting

| Problem | Cause and fix |
| --- | --- |
| `Missing DOWS_LAKE_CONNECTION_STRING in .env` | `.env` is missing or not in the folder you run from. Copy `.env.example` to `.env` and fill it in. |
| `Unauthorized` / connection refused | The connection string is wrong or was regenerated. Copy it again from IoT Hub. Use the **device** connection string, not the hub's. |
| `IotHub has DisableLocalAuth flag set to true` | New IoT Hubs disable SAS-key authentication by default. Enable it: `az iot hub update -n <hub> --set properties.disableLocalAuth=false`. |
| Messages stop after a few hours | The F1 tier allows 8,000 messages/day. 3 sensors × 6/min reach that in about 7.4 hours. Wait for the daily reset (00:00 UTC) or use the S1 tier. |
| Stream Analytics receives nothing | Check the job is *Running* and its input uses the right hub and consumer group, and that `--dry-run` isn't on. |
| `°C` shows as `�C` in the Windows console | Console encoding only; the data is correct. Run `chcp 65001` first. |

## AI disclosure

This code was written with help from Claude (Anthropic), an AI assistant. I reviewed, tested and ran
all of it. See the main repository's README for the full disclosure.
