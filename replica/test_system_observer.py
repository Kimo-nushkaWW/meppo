import json
import tempfile
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from replica.system_observer import SystemObserver


class SystemObserverTests(unittest.TestCase):
    def make_observer(self, root: Path, **kwargs) -> SystemObserver:
        observer = SystemObserver(
            repository=root / "replica",
            config_path=root / "observer_config.json",
            thermal_root=root / "thermal",
            hwmon_root=root / "hwmon",
            proc_meminfo=root / "meminfo",
            **kwargs,
        )
        observer.config.quiet_start = "00:00"
        observer.config.quiet_end = "00:00"
        observer._read_disks = lambda: {"/": 50.0, "/home": 50.0}
        observer._failed_units = lambda: []
        return observer

    def test_collects_temperature_memory_disk_and_failed_service_metrics(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "thermal/thermal_zone0").mkdir(parents=True)
            (root / "thermal/thermal_zone0/temp").write_text("72000")
            (root / "thermal/thermal_zone0/type").write_text("cpu-thermal")
            (root / "hwmon/hwmon0").mkdir(parents=True)
            (root / "hwmon/hwmon0/temp1_input").write_text("68000")
            (root / "hwmon/hwmon0/name").write_text("amdgpu")
            (root / "meminfo").write_text("MemTotal: 1000 kB\nMemAvailable: 100 kB\n")

            observer = self.make_observer(root)
            observer._failed_units = lambda: ["broken.service"]
            metrics = observer.collect_metrics()

            self.assertEqual({item["name"] for item in metrics["temperatures"]}, {"cpu-thermal", "amdgpu"})
            self.assertAlmostEqual(metrics["ram_percent"], 90.0)
            self.assertEqual(metrics["disks"]["/home"], 50.0)
            self.assertEqual(metrics["failed_units"], ["broken.service"])

    def test_deduplicates_until_problem_disappears_and_respects_quiet_mode(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            events = []
            observer = self.make_observer(root, on_event=events.append)
            observer._issues = lambda metrics: [{"key": "ram", "text": "RAM high"}]
            observer.config.min_message_sec = 0
            observer.check_once()
            observer.check_once()
            self.assertEqual(len(events), 1)

            observer._issues = lambda metrics: []
            observer.check_once()
            observer._issues = lambda metrics: [{"key": "ram", "text": "RAM high"}]
            observer.check_once()
            self.assertEqual(len(events), 2)

            observer.set_quiet_mode(True)
            observer._issues = lambda metrics: [{"key": "disk:/", "text": "disk low"}]
            observer.check_once()
            self.assertEqual(len(events), 2)

    def test_reports_syntax_error_only_after_file_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo = root / "replica"
            repo.mkdir()
            source = repo / "edited.py"
            source.write_text("value = 1\n")
            observer = self.make_observer(root, on_event=lambda event: events.append(event))
            events = []
            observer.config.min_message_sec = 0
            observer.check_once()
            self.assertEqual(events, [])

            source.write_text("value = (\n")
            observer.check_once()
            self.assertEqual(len(events), 1)
            self.assertIn("edited.py", events[0]["text"])

    def test_quiet_state_suppresses_then_allows_event(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            events = []
            state = ["processing"]
            observer = self.make_observer(root, on_event=events.append, state_provider=lambda: state[0])
            observer._issues = lambda metrics: [{"key": "temperature:cpu", "text": "hot"}]
            observer.config.min_message_sec = 0
            observer.check_once()
            self.assertEqual(events, [])
            state[0] = "idle"
            observer.check_once()
            self.assertEqual(len(events), 1)

    def test_invalid_persisted_config_uses_defaults(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config_path = root / "observer_config.json"
            config_path.write_text(json.dumps({
                "interval_sec": "inf",
                "quiet_start": {},
                "quiet_end": "27:80",
                "quiet_mode": "yes",
            }))
            observer = SystemObserver(config_path=config_path, repository=root / "replica")
            self.assertEqual(observer.config.interval_sec, 20.0)
            self.assertEqual(observer.config.quiet_start, "23:00")
            self.assertEqual(observer.config.quiet_end, "07:00")
            self.assertFalse(observer.config.quiet_mode)
            observer.config.quiet_start = observer.config.quiet_end = "00:00"
            self.assertFalse(observer._is_quiet())


if __name__ == "__main__":
    unittest.main()
