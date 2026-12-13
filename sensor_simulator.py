# AI disclosure: this file was written with help from Claude (Anthropic), an AI assistant,
# and reviewed, tested and run by Abdullah Al-Hajjar. See the README for details.
"""Rideau Canal Skateway sensor simulator.

Simulates one IoT sensor at each of three locations (Dow's Lake, Fifth Avenue, NAC). Every
10 seconds each sensor sends one JSON reading to Azure IoT Hub with its own device connection
string:

    {"deviceId": "sensor-nac", "location": "NAC", "timestamp": "2026-12-13T03:10:00.000Z",
     "iceThickness": 25.4, "surfaceTemperature": -0.6, "snowAccumulation": 2.1,
     "externalTemperature": -3.2}

The values drift slowly around a per-location baseline (a "random walk" pulled back toward the
baseline) so the 5-minute averages change gradually, as real ice does, instead of jumping around.
The baselines are chosen so the locations usually land in different safety states.

Usage:
    python sensor_simulator.py                 # run until Ctrl+C
    python sensor_simulator.py --minutes 30    # stop after 30 minutes
    python sensor_simulator.py --dry-run       # print readings, send nothing
"""
import argparse
import asyncio
import json
import os
import random
import signal
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

CONFIG_PATH = Path(__file__).parent / "config" / "sensor_config.json"

# Physical limits each value is clamped to, so the random walk never produces nonsense.
LIMITS = {
    "ice_thickness_cm": (5.0, 60.0),
    "surface_temp_c": (-30.0, 8.0),
    "snow_cm": (0.0, 40.0),
    "external_temp_c": (-40.0, 12.0),
}
# How far a value can move per reading (standard deviation) and how strongly it is pulled
# back toward the baseline (0 = never, 1 = immediately).
STEP = {"ice_thickness_cm": 0.15, "surface_temp_c": 0.25, "snow_cm": 0.2, "external_temp_c": 0.3}
PULL = 0.05


class Sensor:
    """One simulated sensor: keeps its current values and produces the next reading."""

    def __init__(self, location, device_id, baseline, rng):
        self.location = location
        self.device_id = device_id
        self.baseline = dict(baseline)
        self.values = dict(baseline)
        self.rng = rng

    def next_reading(self, now=None):
        for key, value in self.values.items():
            drift = self.rng.gauss(0, STEP[key]) + PULL * (self.baseline[key] - value)
            low, high = LIMITS[key]
            self.values[key] = min(high, max(low, value + drift))
        now = now or datetime.now(timezone.utc)
        return {
            "deviceId": self.device_id,
            "location": self.location,
            "timestamp": now.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "iceThickness": round(self.values["ice_thickness_cm"], 2),
            "surfaceTemperature": round(self.values["surface_temp_c"], 2),
            "snowAccumulation": round(self.values["snow_cm"], 2),
            "externalTemperature": round(self.values["external_temp_c"], 2),
        }


def load_config(path=CONFIG_PATH):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


async def run_sensor(sensor, connection_string, interval, stop, dry_run):
    """Sends one reading every `interval` seconds until `stop` is set."""
    client = None
    if not dry_run:
        # Imported here so --dry-run and the unit tests work without the Azure SDK.
        from azure.iot.device import Message
        from azure.iot.device.aio import IoTHubDeviceClient

        client = IoTHubDeviceClient.create_from_connection_string(connection_string)
        await client.connect()
    sent = 0
    loop = asyncio.get_running_loop()
    next_send = loop.time()
    try:
        while not stop.is_set():
            reading = sensor.next_reading()
            if dry_run:
                print(json.dumps(reading))
            else:
                msg = Message(json.dumps(reading))
                # Tell IoT Hub the body is UTF-8 JSON so Stream Analytics can parse it.
                msg.content_type = "application/json"
                msg.content_encoding = "utf-8"
                await client.send_message(msg)
                sent += 1
                print(f"[{reading['timestamp']}] {sensor.location:<12} sent #{sent}: "
                      f"ice {reading['iceThickness']} cm, surface {reading['surfaceTemperature']} °C")
            # Schedule on a fixed 10 s grid rather than "10 s after the last send finished";
            # otherwise the send time adds up and a 5-minute window sometimes gets 29 readings, not 30.
            next_send += interval
            try:
                await asyncio.wait_for(stop.wait(), timeout=max(0, next_send - loop.time()))
            except asyncio.TimeoutError:
                pass
    finally:
        if client:
            await client.shutdown()
    return sent


async def main():
    parser = argparse.ArgumentParser(description="Rideau Canal Skateway sensor simulator")
    parser.add_argument("--minutes", type=float, help="stop after this many minutes")
    parser.add_argument("--dry-run", action="store_true", help="print readings instead of sending them")
    args = parser.parse_args()

    load_dotenv()
    config = load_config()
    interval = config["send_interval_seconds"]
    rng = random.Random()

    sensors = []
    for s in config["sensors"]:
        conn = os.getenv(s["connection_string_env"])
        if not conn and not args.dry_run:
            raise SystemExit(f"Missing {s['connection_string_env']} in .env (see .env.example)")
        sensors.append((Sensor(s["location"], s["device_id"], s["baseline"], rng), conn))

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    try:
        loop.add_signal_handler(signal.SIGINT, stop.set)
    except NotImplementedError:  # Windows: Ctrl+C raises KeyboardInterrupt instead
        pass
    if args.minutes:
        loop.call_later(args.minutes * 60, stop.set)

    print(f"Sending a reading from {len(sensors)} sensors every {interval} s. Press Ctrl+C to stop.")
    tasks = [run_sensor(sensor, conn, interval, stop, args.dry_run) for sensor, conn in sensors]
    try:
        totals = await asyncio.gather(*tasks)
    except (KeyboardInterrupt, asyncio.CancelledError):
        stop.set()
        return
    if not args.dry_run:
        print(f"Stopped. Messages sent: {sum(totals)}")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Stopped.")
