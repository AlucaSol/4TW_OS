# Battery protection and Wi-Fi Setup

These features use components already present in 4TW-OS. They add no Ubuntu
package, desktop, terminal, panel, tray, launcher, browser or remote service.

## Automatic battery protection

Ubuntu's installed `systemd-battery-check` is an initramfs boot-time safeguard,
not a continuous session monitor. UPower, `acpid`, power-profiles-daemon and a
desktop power manager are not installed. Logind handles the physical power key
but does not monitor a capacity threshold. A small 4TW monitor is therefore
enabled in Online, Offline Typewriter and Wi-Fi Setup modes.

It reuses `battery_states()` and `monitored_battery_state()` in
`/usr/local/lib/4tw/appliance.py`, the same `/sys/class/power_supply/BAT*`
reader used by Ctrl+Alt+B. Every 25 seconds it checks capacity and status:

- crossing downward through 10% while Discharging shows one low warning;
- crossing downward through 6% shows one critical warning;
- crossing downward through 4% shows a shutdown warning, waits two seconds,
  and rechecks the battery;
- only a confirmed Discharging state at or below 4% calls the existing
  `/usr/local/sbin/4tw-poweroff` clean path.

Charging or Full resets the volatile warning cycle and never shuts down.
Unknown, mixed, absent or unreadable state does not shut down. No warning state
is written to the USB. A machine with no `BAT*` exits the monitor quietly.

During Wi-Fi Setup the existing monitor writes its fixed warning text to
`/dev/tty1`; it does not start Mako or another graphical component. Once Online
or Offline starts, the same monitor resumes its normal Mako overlay path.

The normal systemd shutdown gives Firefox and FocusWriter their ordinary close
handling and unmounts filesystems; `4tw-poweroff` also calls `sync`. Firefox's
persistent profile is not cleared. FocusWriter 1.9.0 keeps a persistent
five-minute emergency recovery cache, but it has no verified timed save to the
open document. Ctrl+S remains necessary, and unsaved text is not guaranteed.

Runtime paths:

| Responsibility | Path |
| --- | --- |
| Shared battery/sysfs and notification logic | `/usr/local/lib/4tw/appliance.py` |
| Threshold state and polling loop | `/usr/local/lib/4tw/battery_monitor.py` |
| No-argument entry point | `/usr/local/libexec/4tw-battery-monitor` |
| All-mode service | `/etc/systemd/system/4tw-battery-monitor.service` |
| Clean shutdown integration | `/usr/local/sbin/4tw-poweroff` |
| FocusWriter recovery location | `/home/kiosk/.local/share` |

## Wi-Fi Setup mode

GRUB offers `4TW Online`, `Offline Typewriter`, and `Wi-Fi Setup`, passing one
fixed `4tw.mode=` value to the shared root filesystem. Only Online or Offline
may be the persistent default; Wi-Fi Setup is manually selected.

For `4tw.mode=wifi-setup`, the kernel and minimal systemd userspace start,
`4tw-configure` starts NetworkManager, and a root-owned fixed-purpose Python
program takes `/dev/tty1`. The setup service is ordered before `getty@tty1`, so
automatic kiosk login cannot start Sway, Firefox or FocusWriter until setup
finishes. Mako is also absent. The program uses only fixed menu choices and
Python's non-echoing `getpass`; it exposes no command or shell prompt.

**Test Wi-Fi** validates the current UTF-8 values, writes a mode-0600 root-only
candidate keyfile under `/run/NetworkManager/system-connections`, and asks
NetworkManager to load and activate its fixed UUID. The password is never an
`nmcli` argument. The attempt is bounded to 18 seconds. Each attempt removes
stale candidate state first; failure removes it again. After success, the
plaintext transfer file is deleted immediately while the temporary in-memory
NetworkManager profile may remain active until the next action. Testing never
changes `4tw.cfg`.

Saving is a separate explicit action. The editor Base64-encodes UTF-8 values,
changes only `wifi_ssid_b64` and `wifi_psk_b64`, preserves comments and all
other/future settings, fsyncs a same-filesystem temporary file, atomically
replaces `4tw.cfg`, then flushes writes. Untested or changed values require a
**Save anyway** confirmation.

**Save and Start Online** cleans the temporary connection, reads the newly
saved configuration and calls `enter_online()` in `appliance.py`—the same
canonical function used by normal Online boot. It creates the ordinary runtime
NetworkManager profile, attempts connection, changes `/run/4tw/mode` to
`online`, then returns. The waiting getty starts the normal kiosk login, Sway
and the one canonical Firefox launcher without a reboot. If connection fails,
the unchanged Online failure prompt appears.

Cancel offers only Start Online with the previously saved settings, Start
Offline Typewriter, Return to Setup, or Power Off. The latter uses the existing
clean poweroff helper. Manual SSID entry remains available for hidden networks.
Wi-Fi association is the test criterion; no captive-portal browser is added.

Runtime paths:

| Responsibility | Path |
| --- | --- |
| Third GRUB entry | `/usr/local/sbin/4tw-refresh-boot` |
| Mode validation and canonical Online handoff | `/usr/local/lib/4tw/appliance.py` |
| Console UI, config editor and NM test | `/usr/local/lib/4tw/wifi_setup.py` |
| No-argument console entry point | `/usr/local/libexec/4tw-wifi-setup-console` |
| Mode-gated TTY service | `/etc/systemd/system/4tw-wifi-setup.service` |
| Getty ordering | `/etc/systemd/system/getty@tty1.service.d/4tw.conf` |
| Graphical fail-closed dispatch | `/usr/local/libexec/4tw-session` |
| Saved source of truth | `/config/4tw.cfg` on `4TW-CONFIG` |
| Temporary test transfer file | `/run/NetworkManager/system-connections/4tw-wifi-test.nmconnection` |

The retired `4tw-wifi-setup-server`, `4tw-wifi-setup-browser` and
`sway-wifi-setup.conf` files are deliberately absent. Wi-Fi Setup no longer has
an HTTP server, URL, Firefox policy exception or Firefox profile.

## Physical Acer checklist

Battery tests, not yet claimed as passed:

1. Confirm Ctrl+Alt+B still shows real battery data in Online and Offline.
2. While safely supervised, confirm the one-time 10% and 6% warnings, including
   readable text warnings while the setup console is open.
3. Connect AC at low charge and confirm no critical shutdown occurs.
4. Confirm a genuinely discharging 4% state takes the normal clean shutdown
   path, WRITING is readable afterward, and Firefox login persists.
5. In Offline mode, save with Ctrl+S and separately test FocusWriter's recovery
   behavior without treating it as guaranteed autosave.

Wi-Fi tests, not yet claimed as passed:

1. Select Wi-Fi Setup and confirm a text screen appears before kiosk login;
   Firefox, Sway and FocusWriter must not be running.
2. Confirm the existing SSID can appear but the existing password never does.
3. Test a nonexistent SSID, then a wrong password, then valid credentials.
4. Confirm a successful Test connects without changing `4tw.cfg` and the
   plaintext candidate file has been removed.
5. Edit a tested value and confirm the display returns to UNTESTED.
6. Choose Save and Start Online; confirm Sway/Firefox starts without reboot and
   the configured start URL loads.
7. On a later Online boot, confirm saved credentials reconnect.
8. Confirm no plaintext password appears in `journalctl`, process arguments or
   persistent configuration.

The next combined Release build must inspect these paths in the final IMG.
This source change deliberately does not build or modify an IMG.
