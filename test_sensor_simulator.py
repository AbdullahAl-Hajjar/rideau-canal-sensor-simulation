# AI disclosure: written with help from Claude (Anthropic); reviewed and run by Abdullah Al-Hajjar.
"""Unit tests for the simulator (no Azure needed): python -m unittest -v"""
import random
import unittest
from datetime import datetime, timezone

from sensor_simulator import LIMITS, Sensor, load_config


class SensorTests(unittest.TestCase):
    def setUp(self):
        self.sensor = Sensor("NAC", "sensor-nac",
                             {"ice_thickness_cm": 25.5, "surface_temp_c": -0.5, "snow_cm": 2.0, "external_temp_c": -3.0},
                             random.Random(42))

    def test_reading_has_the_required_fields(self):
        r = self.sensor.next_reading(datetime(2026, 12, 13, 3, 10, tzinfo=timezone.utc))
        self.assertEqual(set(r), {"deviceId", "location", "timestamp", "iceThickness", "surfaceTemperature",
                                  "snowAccumulation", "externalTemperature"})
        self.assertEqual(r["timestamp"], "2026-12-13T03:10:00.000Z")
        self.assertEqual(r["location"], "NAC")

    def test_values_stay_within_physical_limits_and_near_baseline(self):
        for _ in range(5000):
            r = self.sensor.next_reading()
            self.assertGreaterEqual(r["snowAccumulation"], LIMITS["snow_cm"][0])
            self.assertLessEqual(r["iceThickness"], LIMITS["ice_thickness_cm"][1])
        # mean reversion keeps the long-run value close to the baseline
        self.assertLess(abs(self.sensor.values["ice_thickness_cm"] - 25.5), 5)

    def test_config_has_three_locations_sending_every_10_seconds(self):
        config = load_config()
        self.assertEqual(config["send_interval_seconds"], 10)
        self.assertEqual([s["location"] for s in config["sensors"]], ["Dow's Lake", "Fifth Avenue", "NAC"])


if __name__ == "__main__":
    unittest.main()
