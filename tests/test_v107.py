"""v1.0.7 checks: radar priority, weather history, Met Office forecast, Birdy feed, config."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from dashboard import birds, demo, radar, weather
from dashboard.configstore import Store, default_config


class RadarTests(unittest.TestCase):
    def test_military_flag_and_nearest_priority(self):
        payload = {
            "ac": [
                {"hex": "aaa111", "flight": "BAW142  ", "lat": 54.34, "lon": -0.72, "alt_baro": 34000, "gs": 445, "track": 315, "t": "A320", "r": "G-XWBA", "dbFlags": 0},
                {"hex": "bbb222", "flight": "RRR1234", "lat": 54.22, "lon": -0.91, "alt_baro": 28000, "gs": 410, "track": 90, "t": "A332", "r": "ZZ330", "dbFlags": 1},
                {"hex": "ccc333", "flight": "EZY81", "lat": 54.50, "lon": -0.60, "alt_baro": 18000, "gs": 360, "track": 180, "t": "A319", "dbFlags": 0},
            ]
        }
        rows = radar.parse_feed(payload, 54.294, -0.840)
        self.assertEqual(len(rows), 3)
        featured = radar.pick_featured(rows)
        self.assertTrue(featured["military"])
        self.assertEqual(featured["callsign"], "RRR1234")
        self.assertEqual(featured["category"], "military")
        commercial = radar.pick_featured([item for item in rows if not item["military"]])
        self.assertEqual(commercial["callsign"], "BAW142")
        self.assertGreater(commercial["speedMph"], 500)

    def test_route_parsers_and_unknown_fallback(self):
        lol = radar.parse_route_adsblol(
            [{
                "callsign": "BAW142",
                "_airport_codes_iata": "LHR-MAN",
                "_airports": [
                    {"iata": "LHR", "location": "London"},
                    {"iata": "MAN", "location": "Manchester"},
                ],
                "airline_code": "BAW",
                "plausible": True,
            }],
            "BAW142",
        )
        self.assertEqual(lol["origin"], "LHR")
        self.assertEqual(lol["destination"], "MAN")
        db = radar.parse_route_adsbdb({
            "response": {
                "flightroute": {
                    "airline": {"name": "British Airways", "icao": "BAW"},
                    "origin": {"iata_code": "DEL", "municipality": "New Delhi"},
                    "destination": {"iata_code": "LHR", "municipality": "London"},
                }
            }
        })
        self.assertEqual(db["originCity"], "New Delhi")
        self.assertEqual(db["airlineName"], "British Airways")
        fallback = radar.fallback_route({"military": True})
        self.assertEqual(fallback["originCity"], "Military")

    def test_aircraft_classes(self):
        self.assertEqual(radar.aircraft_class("B77W"), "widebody")
        self.assertEqual(radar.aircraft_class("A320"), "narrowbody")
        self.assertEqual(radar.aircraft_class("DH8D"), "turboprop")
        self.assertEqual(radar.aircraft_class("H145"), "helicopter")
        self.assertEqual(radar.aircraft_class("EUFI", True), "fighter")


class WeatherHistoryForecastTests(unittest.TestCase):
    def test_history_series_reads_temp_rain_and_wind(self):
        payload = {
            "data": {
                "outdoor": {"temperature": {"unit": "°C", "list": {"1700000000": "4.2", "1700003600": "5.1"}}},
                "wind": {"wind_speed": {"unit": "km/h", "list": {"1700000000": "18", "1700003600": "22"}}},
                "rainfall": {
                    "rain_rate": {"unit": "mm/h", "list": {"1700000000": "0.4"}},
                    "daily": {"unit": "mm", "list": {"1700000000": "3.6"}},
                },
            }
        }
        rows = weather.parse_cloud_history_series(payload)
        self.assertEqual(len(rows), 2)
        self.assertAlmostEqual(rows[0]["temp"], 4.2)
        self.assertAlmostEqual(rows[0]["windSpeed"], 18.0)
        self.assertAlmostEqual(rows[0]["rainRate"], 0.4)
        self.assertAlmostEqual(rows[0]["rainToday"], 3.6)

    def test_history_series_reads_piezo_rain_rate(self):
        payload = {
            "data": {
                "outdoor": {"temperature": {"unit": "°C", "list": {"1700000000": "4.2"}}},
                "rainfall": {
                    "rain_rate": {"unit": "mm/h", "list": {"1700000000": "0.0"}},
                    "daily": {"unit": "mm", "list": {"1700000000": "0.0"}},
                },
                "rainfall_piezo": {
                    "rain_rate": {"unit": "mm/h", "list": {"1700000000": "1.6"}},
                    "daily": {"unit": "mm", "list": {"1700000000": "2.4"}},
                },
            }
        }
        rows = weather.parse_cloud_history_series(payload)
        self.assertEqual(len(rows), 1)
        self.assertAlmostEqual(rows[0]["rainRate"], 1.6)
        self.assertAlmostEqual(rows[0]["rainToday"], 2.4)

    def test_ukmo_daily_includes_rain_and_wind(self):
        payload = {
            "current": {"weather_code": 61},
            "hourly": {"time": [], "temperature_2m": [], "precipitation": [], "weather_code": []},
            "daily": {
                "time": ["2026-12-12", "2026-12-13", "2026-12-14", "2026-12-15", "2026-12-16"],
                "temperature_2m_max": [6.2, 5.1, 7.0, 4.0, 6.4],
                "temperature_2m_min": [1.8, 0.6, 3.1, -0.2, 2.2],
                "weather_code": [61, 3, 63, 71, 2],
                "precipitation_sum": [3.6, 0.4, 6.2, 1.1, 0.0],
                "precipitation_probability_max": [80, 30, 75, 40, 15],
                "wind_speed_10m_max": [18, 14, 22, 12, 10],
                "wind_direction_10m_dominant": [247, 270, 225, 315, 0],
                "sunrise": ["2026-12-12T08:12"],
                "sunset": ["2026-12-12T15:47"],
            },
        }
        parsed = weather.parse_open_meteo(payload, "Europe/London")
        self.assertEqual(len(parsed["daily"]), 5)
        self.assertEqual(parsed["daily"][0]["label"], "Today")
        self.assertEqual(parsed["daily"][0]["rainChance"], 80)
        self.assertAlmostEqual(parsed["daily"][0]["rain"], 3.6)
        self.assertEqual(parsed["daily"][0]["wind"], 18)
        self.assertEqual(parsed["daily"][2]["text"], "Rain")

    def test_metoffice_daily_parser(self):
        payload = {
            "features": [{
                "properties": {
                    "timeSeries": [
                        {"time": "2026-12-12T00:00:00Z", "dayMaxScreenTemperature": 6.4, "nightMinScreenTemperature": 1.7, "dayProbabilityOfPrecipitation": 70, "dayPrecipitationAmount": 2.2, "midday10MWindSpeed": 5, "midday10MWindDirection": 240, "daySignificantWeatherCode": 12},
                        {"time": "2026-12-13T00:00:00Z", "dayMaxScreenTemperature": 5.0, "nightMinScreenTemperature": 0.5, "dayProbabilityOfPrecipitation": 20, "dayPrecipitationAmount": 0.1, "midday10MWindSpeed": 4, "midday10MWindDirection": 270, "daySignificantWeatherCode": 7},
                    ]
                }
            }]
        }
        parsed = weather.parse_metoffice_daily(payload, "Europe/London")
        self.assertEqual(parsed["source"], "metoffice")
        self.assertEqual(parsed["daily"][0]["text"], "Light rain")
        self.assertEqual(parsed["daily"][0]["rainChance"], 70)


class BirdyFeedTests(unittest.TestCase):
    def test_notifications_feed_shape(self):
        payload = {
            "unread": 1,
            "notifications": [
                {"id": 9, "kind": "watched", "scientificName": "Erithacus rubecula", "commonName": "Robin", "time": "14:52:01", "title": "Robin heard", "body": "On your watchlist · heard 14:52"},
                {"id": 8, "kind": "back", "scientificName": "Troglodytes troglodytes", "commonName": "Wren", "time": "13:48:00", "title": "Wren is back", "body": "First since 12 Nov"},
            ],
        }
        notes = birds.parse_notifications(payload)
        self.assertEqual(notes[0]["name"], "Robin")
        self.assertEqual(notes[0]["time"], "14:52")
        self.assertEqual(notes[0]["kind"], "watched")
        self.assertEqual(notes[1]["title"], "Wren is back")
        self.assertEqual(birds.parse_notifications({"nope": 1}), [])

    def test_demo_birds_include_notifications(self):
        payload = demo.birds()
        self.assertTrue(payload["notifications"])
        self.assertEqual(payload["notifications"][0]["name"], "Robin")


class ConfigAndInstallTests(unittest.TestCase):
    def test_defaults_keep_saved_keys_and_new_fields_merge(self):
        defaults = default_config()
        self.assertEqual(defaults["latitude"], 54.294)
        self.assertEqual(defaults["longitude"], -0.840)
        self.assertEqual(defaults["birdnet"]["url"], "http://birdnetpi1.local:3001/")
        self.assertEqual(defaults["metoffice"]["apiKey"], "")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps({
                "ecowitt": {"apiKey": "example-api-key", "mac": "AA:BB:CC:DD:EE:FF", "applicationKey": "example-app-key"},
                "latitude": 54.280,
                "longitude": -0.851,
                "birdnet": {"url": "http://birdy.lan:3001/"},
            }), encoding="utf-8")
            loaded = Store(path).snapshot()
            self.assertEqual(loaded["ecowitt"]["apiKey"], "example-api-key")
            self.assertEqual(loaded["latitude"], 54.280)
            self.assertEqual(loaded["birdnet"]["url"], "http://birdy.lan:3001/")
            self.assertIn("apiKey", loaded["metoffice"])
            kept = Store(path).save({"metoffice": {"apiKey": "example-metoffice-key"}})
            again = Store(path).save({"metoffice": {"apiKey": ""}})
            self.assertEqual(kept["metoffice"]["apiKey"], "example-metoffice-key")
            self.assertEqual(again["metoffice"]["apiKey"], "example-metoffice-key")
            cameras = Path(tmp) / "cameras.json"
            cameras.write_text('{"keep": true}\n', encoding="utf-8")
            self.assertTrue(cameras.is_file())

    def test_splash_and_home_layout_strings(self):
        root = Path(__file__).resolve().parents[1]
        splash = root / "assets" / "plymouth-splash.png"
        self.assertTrue(splash.is_file())
        from PIL import Image
        image = Image.open(splash)
        self.assertEqual(image.size, (1920, 1200))
        self.assertEqual(image.getpixel((0, 0)), (0, 0, 0))
        install = (root / "install.sh").read_text(encoding="utf-8")
        updater = (root / "scripts" / "apply-update.sh").read_text(encoding="utf-8")
        splash_sh = (root / "scripts" / "install-splash.sh").read_text(encoding="utf-8")
        self.assertIn("install-splash.sh", install)
        self.assertIn("install-splash.sh", updater)
        self.assertIn("disable_splash=1", splash_sh)
        self.assertIn("plymouth.ignore-serial-consoles", splash_sh)
        self.assertIn("logo.nologo", splash_sh)
        self.assertNotRegex(install, r"rm\s[^\n]*config\.json")
        self.assertNotRegex(install, r"rm\s[^\n]*cameras\.json")
        js = (root / "dashboard" / "static" / "app.js").read_text(encoding="utf-8")
        css = (root / "dashboard" / "static" / "app.css").read_text(encoding="utf-8")
        self.assertIn("radarHomeCard", js)
        self.assertIn("wx-graph", js)
        self.assertIn("birdfeed", js)
        self.assertIn("SAVER_MS = 180000", js)
        self.assertIn("object-fit:cover", css.replace(" ", ""))
        self.assertNotIn("Humidity", js[js.index("function renderHome"):js.index("function setText")])
        version = (root / "VERSION").read_text(encoding="utf-8").strip()
        self.assertEqual(version, "1.0.13")
        self.assertEqual(demo.radar()["featured"]["military"], True)
        self.assertEqual(len(demo.weather()["daily"]), 5)


if __name__ == "__main__":
    unittest.main()
