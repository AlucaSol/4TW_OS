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

GRUB now offers `4TW Online`, `Offline Typewriter`, and `Wi-Fi Setup`, passing
one fixed `4tw.mode=` value to the shared root filesystem. Only Online or
Offline may be the persistent default; Wi-Fi Setup is manually selected.

Wi-Fi Setup starts NetworkManager and a fixed-purpose Python HTTP service at
`http://127.0.0.1:48771/`. The service rejects a non-loopback bind. A separate
Firefox kiosk profile is created under `/run/user/1000`, disables form/password
remembering, and is removed on exit. Its generated Firefox policy blocks every
destination except that exact loopback page. The persistent Online Firefox
profile is not opened or changed.

**Test Wi-Fi** validates the current UTF-8 values, writes a root-only candidate
keyfile under `/run/NetworkManager/system-connections`, and asks NetworkManager
to load and activate its fixed UUID. The password is in neither the `nmcli`
arguments nor a URL. The total attempt is bounded to 18 seconds. Each attempt
removes stale candidate state first; failure removes it again. Success may
remain active only for the rest of Setup mode and never changes `4tw.cfg`.

Saving is a separate explicit action. The editor Base64-encodes UTF-8 values,
changes only `wifi_ssid_b64` and `wifi_psk_b64`, preserves comments and all
other/future settings, fsyncs a same-filesystem temporary file, atomically
replaces `4tw.cfg`, then flushes writes. Untested or changed values require a
**Save Anyway** confirmation. Save and Restart uses a normal reboot to the
ordinary menu and does not change `default_mode`. Shut Down never saves.

Runtime paths:

| Responsibility | Path |
| --- | --- |
| Third GRUB entry | `/usr/local/sbin/4tw-refresh-boot` |
| Mode validation/configuration | `/usr/local/lib/4tw/appliance.py` |
| Sway dispatch | `/usr/local/libexec/4tw-session` |
| Setup Sway policy | `/etc/4tw/sway-wifi-setup.conf` |
| Loopback UI, config editor and NM test | `/usr/local/lib/4tw/wifi_setup.py` |
| Root service entry point | `/usr/local/libexec/4tw-wifi-setup-server` |
| Mode-gated service | `/etc/systemd/system/4tw-wifi-setup.service` |
| Ephemeral browser launcher | `/usr/local/libexec/4tw-wifi-setup-browser` |
| Saved source of truth | `/config/4tw.cfg` on `4TW-CONFIG` |
| Runtime test profile | `/run/NetworkManager/system-connections/4tw-wifi-test.nmconnection` |

## Physical Acer checklist

Battery tests, not yet claimed as passed:

1. Confirm Ctrl+Alt+B still shows real battery data in each relevant mode.
2. While safely supervised, confirm the one-time 10% and 6% warnings.
3. Connect AC at low charge and confirm no critical shutdown occurs.
4. Confirm a genuinely discharging 4% state takes the normal clean shutdown
   path, WRITING is readable afterward, and Firefox login persists.
5. In Offline mode, save with Ctrl+S and separately test FocusWriter's recovery
   behavior without treating it as guaranteed autosave.

Wi-Fi tests, not yet claimed as passed:

1. Confirm the third boot choice opens the local form without internet.
2. Test a nonexistent SSID, then a wrong password, then valid credentials.
3. Confirm a successful Test connects without changing `4tw.cfg`.
4. Edit a tested value and confirm the display returns to UNTESTED.
5. Save, restart, and confirm Online connects from the Base64 values.
6. Confirm the Setup browser remains local-only after connection and that no
   plaintext password appears in `journalctl` or process arguments.

The next combined Release build must inspect these paths in the assembled
rootfs and final IMG. This source change itself deliberately does not build or
modify an IMG.
