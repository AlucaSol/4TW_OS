"""Volatile low-battery warning state and fixed clean-shutdown loop."""
from dataclasses import dataclass
import subprocess
import time

from appliance import monitored_battery_state, notify

LOW_WARNING = 10
CRITICAL_WARNING = 6
SHUTDOWN_LEVEL = 4
POLL_SECONDS = 25


@dataclass
class BatteryCycle:
    previous: float | None = None
    warned_low: bool = False
    warned_critical: bool = False
    shutdown_requested: bool = False

    def reset(self):
        self.previous = None
        self.warned_low = False
        self.warned_critical = False
        self.shutdown_requested = False

    def observe(self, state):
        """Return threshold events; ambiguous/non-discharging states never act."""
        if state is None:
            return ()
        if state.status in {"Charging", "Full"}:
            self.reset()
            return ()
        if state.status != "Discharging" or state.capacity is None:
            self.previous = None
            return ()
        capacity = state.capacity
        if capacity > LOW_WARNING:
            self.warned_low = False
        if capacity > CRITICAL_WARNING:
            self.warned_critical = False
        if capacity > SHUTDOWN_LEVEL:
            self.shutdown_requested = False
        previous = 101 if self.previous is None else self.previous
        events = []
        if previous > LOW_WARNING >= capacity and not self.warned_low:
            self.warned_low = True
            events.append("low")
        if previous > CRITICAL_WARNING >= capacity and not self.warned_critical:
            self.warned_critical = True
            events.append("critical")
        if previous > SHUTDOWN_LEVEL >= capacity and not self.shutdown_requested:
            self.shutdown_requested = True
            events.append("shutdown")
        self.previous = capacity
        return tuple(events)


def clean_poweroff(runner=subprocess.run):
    return runner(["/usr/bin/sudo", "-n", "/usr/local/sbin/4tw-poweroff"],
                  check=False, timeout=15).returncode == 0


def run_monitor(reader=monitored_battery_state, notifier=notify, poweroff=clean_poweroff,
                sleeper=time.sleep, poll_seconds=POLL_SECONDS):
    """Poll one shared sysfs reader; exit harmlessly when no battery exists."""
    state = reader()
    if state is None:
        return "no-battery"
    cycle = BatteryCycle()
    while state is not None:
        for event in cycle.observe(state):
            capacity = round(state.capacity)
            if event == "low":
                notifier(f"LOW BATTERY\n\nBattery: {capacity}%\n\nPlease connect power soon.", 8000)
            elif event == "critical":
                notifier(
                    f"CRITICAL BATTERY\n\nBattery: {capacity}%\n\n"
                    "Please save your work or connect power.\n\n"
                    f"Automatic clean shutdown at {SHUTDOWN_LEVEL}%.", 12000)
            elif event == "shutdown":
                notifier(
                    f"BATTERY SAFETY SHUTDOWN\n\nBattery: {capacity}%\n\n"
                    "Connect power now to cancel. Clean shutdown is starting.", 12000)
                # A short final re-read prevents shutdown if AC was connected
                # while the critical notification was being displayed.
                sleeper(2)
                confirmed = reader()
                if (confirmed is not None and confirmed.status == "Discharging" and
                        confirmed.capacity is not None and confirmed.capacity <= SHUTDOWN_LEVEL):
                    poweroff()
                    return "shutdown"
                cycle.observe(confirmed)
                state = confirmed
                break
        sleeper(poll_seconds)
        state = reader()
    return "no-battery"
