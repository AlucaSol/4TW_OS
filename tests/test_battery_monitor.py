#!/usr/bin/python3
from pathlib import Path
import sys
import tempfile
import unittest

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "rootfs-overlay/usr/local/lib/4tw"))
from appliance import BatteryState, monitored_battery_state
from battery_monitor import BatteryCycle, run_monitor


def state(capacity, status):
    return BatteryState("BAT0", Path("/sys/class/power_supply/BAT0"), capacity, status)


class BatteryMonitorTests(unittest.TestCase):
    def test_requested_crossings_and_once_per_cycle(self):
        cycle = BatteryCycle()
        self.assertEqual(cycle.observe(state(11, "Discharging")), ())
        self.assertEqual(cycle.observe(state(9, "Discharging")), ("low",))
        self.assertEqual(cycle.observe(state(8, "Discharging")), ())
        self.assertEqual(cycle.observe(state(7, "Discharging")), ())
        self.assertEqual(cycle.observe(state(5, "Discharging")), ("critical",))
        self.assertEqual(cycle.observe(state(3, "Discharging")), ("shutdown",))

    def test_charging_at_four_never_shuts_down_and_resets_cycle(self):
        cycle = BatteryCycle()
        cycle.observe(state(9, "Discharging"))
        self.assertEqual(cycle.observe(state(4, "Charging")), ())
        self.assertFalse(cycle.warned_low)
        self.assertEqual(cycle.observe(state(9, "Discharging")), ("low",))

    def test_unknown_status_is_conservative(self):
        cycle = BatteryCycle()
        self.assertEqual(cycle.observe(state(2, "Unknown")), ())
        self.assertFalse(cycle.shutdown_requested)

    def test_no_battery_exits_cleanly(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertIsNone(monitored_battery_state(Path(folder)))
        self.assertEqual(run_monitor(reader=lambda: None, sleeper=lambda _seconds: None), "no-battery")

    def test_final_ac_recheck_cancels_poweroff(self):
        readings = iter((state(3, "Discharging"), state(4, "Charging"), None))
        notifications, shutdowns = [], []
        result = run_monitor(reader=lambda: next(readings),
                             notifier=lambda message, timeout: notifications.append((message, timeout)),
                             poweroff=lambda: shutdowns.append(True), sleeper=lambda _seconds: None,
                             poll_seconds=0)
        self.assertEqual(result, "no-battery")
        self.assertFalse(shutdowns)
        self.assertTrue(any("BATTERY SAFETY SHUTDOWN" in message for message, _ in notifications))

    def test_confirmed_critical_state_uses_mock_poweroff(self):
        readings = iter((state(3, "Discharging"), state(3, "Discharging")))
        shutdowns = []
        result = run_monitor(reader=lambda: next(readings), notifier=lambda *_args: True,
                             poweroff=lambda: shutdowns.append(True), sleeper=lambda _seconds: None)
        self.assertEqual(result, "shutdown")
        self.assertEqual(shutdowns, [True])


if __name__ == "__main__":
    unittest.main(verbosity=2)
