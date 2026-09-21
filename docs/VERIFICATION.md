# Release verification

## Pending battery protection and text Wi-Fi Setup - configured rootfs only

On 21 September the canonical `configure` stage installed the pending runtime
into `/home/<build-user>/4tw-ubuntu-sway-build/.work/rootfs` using the existing Ubuntu
26.04 build and cache. It did not invoke the packages, IMG, IMG-verification,
compression or export stages. The recorded runtime-source digest is:

```text
5605a92a4c2bc4a6ef604db12c5222180caaa412523e0b12279d7d15ab317df6
```

A fresh digest of the source tree produced the same value.

Battery simulation passed all required cases: Charging at 4% never shuts down;
11->9 warns once at 10%; 9->8 does not repeat; 7->5 warns once at 6%; 5->3
requests the mocked clean shutdown; an AC recheck cancels the pending action;
unknown status is conservative; and no `BAT*` exits quietly. Static inspection
confirmed fixed 10/6/4 thresholds, a 25-second poll, shared sysfs logic, no
shell execution, and only the exact `sudo -n /usr/local/sbin/4tw-poweroff`
critical action.

Nine Wi-Fi-console tests passed ASCII and Unicode input, empty/invalid input,
UTF-8 Base64 conversion, preservation of comments and unrelated/future config
keys, atomic replacement, fixed runtime-keyfile permissions, password absence
from every NetworkManager command, success/not-found/authentication/timeout
responses, repeated-test cleanup, Test-without-Save, tested Save, untested
confirmation, changed-candidate invalidation, existing-SSID default, hidden
existing-password handling, clean poweroff, fixed Cancel choices and direct
Online handoff. The success test confirmed the plaintext candidate keyfile is
deleted after NetworkManager loads it.

Static inspection confirmed that `4tw.mode=wifi-setup` selects the tty1 console
service before getty/autologin; the console contains no HTTP server, setup URL,
browser launch or shell escape. Its service has no Internet socket family and
may write only `/config`, `/run/4tw`, and NetworkManager's RAM-backed connection
directory. NetworkManager receives the password only through
`/run/NetworkManager/system-connections/4tw-wifi-test.nmconnection`, mode 0600,
under a fixed temporary profile with an 18-second deadline. The console's
direct transition calls the same `enter_online` function used by normal Online
boot. Online and Offline remain unchanged, while setup blocks the graphical
session until one of those modes is selected.

The former `4tw-wifi-setup-server`, `4tw-wifi-setup-browser`, and
`sway-wifi-setup.conf` files are absent from the configured rootfs. The normal
Firefox policy explicitly contains no setup localhost URL; its dynamic
`start_url`, `site_lock`, and `allowed_extra_domains` behavior is unchanged.

The complete configure pass also succeeded for 21 shared helper tests, 8 site
policy tests, 5 browser-session tests, 8 timezone tests, 6 RTC tests, the
three-entry GRUB tests and canonical same-boot Online handoff, 14 portability
tests, 4 compression tests, 4 cleanup tests, rootfs
ownership/package/service inspection, the active RTC no-write audit, Sway's
validator for the shared, Online and Offline configs, exact sudo allow/deny checks,
headless FocusWriter and real Firefox policy/navigation smoke testing. Firefox
loaded 4thewords and blocked both clicked and direct external navigation.

Configured-rootfs inspection found `network-manager 1.54.3-2ubuntu3`, `systemd
259.5-0ubuntu3.4`, `python3-minimal 3.14.3-0ubuntu2`, `focuswriter 1.9.0-1` and
`firefox 155.0.1~build1`. UPower, `acpid`, power-profiles-daemon and
network-manager-gnome are absent. All new runtime code is root-owned and not
group/world-writable; the two services are enabled, the Wi-Fi service is
kernel-mode-gated and TTY-bound, and the setup launcher is mode 0755 while its
Python module is mode 0644. `systemd-analyze --root=... verify` returned zero
for the installed Wi-Fi, battery and tty1/getty units. New packages: zero.
Installed-package size delta: 0 KiB.

The GitHub release-size gate remains strict at less than 2,147,483,648 bytes.
The existing 1,457,909,845-byte compressed artifact retains about 658 MiB of
headroom but predates this source. No size claim is made for the next artifact
until the normal combined Release build runs its compression gate.

The physical Acer battery thresholds, real Wi-Fi association/error
classification, console presentation, same-boot handoff and plaintext-log
audit remain explicitly deferred. See `docs/BATTERY-WIFI-SETUP.md`. The existing
IMG and its checksum below remain unchanged and do not contain this pending
feature.

## Pending dynamic-site/Return-Home change - configured rootfs only

On 13 September the source-controlled Firefox policy was separated into an
installed hostname-free base template and a boot-rendered current policy. The
Windows-readable defaults now include `site_lock=auto` and
`allowed_extra_domains=`. Online Sway alone binds Ctrl+Alt+R to the fixed
Return Home helper; Offline FocusWriter is not targeted.

Source tests passed:

- 21 existing helper tests, including the revised HTTP(S) URL/hostname parser;
- 7 dynamic-policy tests covering 4thewords, a changed hostname/path, exact
  subdomain scope, extra domains, `site_lock=off`, malformed fallback,
  injection-like data, preservation of base policy, and no unchanged rewrite;
- 5 browser-session tests covering graceful and bounded forced termination,
  exact Online supervisor targeting, minimal session-state deletion, canonical
  one-URL arguments, and coalesced repeated reset requests.

The canonical `configure` stage was then run against the existing Ubuntu 26.04
native build and package cache. It passed Python compilation, all helper suites,
14 portability checks, 4 compression checks, 4 cleanup-safety checks, rootfs
inspection, RTC no-write inspection, all three Sway syntax checks, exact sudo
allow/deny checks, the headless FocusWriter test, and the real Firefox smoke
test. Firefox loaded 4thewords in one tab with the generated policy active;
both a clicked `example.com` link and direct `example.org` navigation reached
Firefox's `blockedByPolicy` document without adding a tab.

The assembled runtime is at
`/home/<build-user>/4tw-ubuntu-sway-build/.work/rootfs`. Its recorded configured-source
digest and a fresh digest both equal
`53d0ee84feb143b546b56d77973475638e4a4fa6cbc4928c677a0026dcf568d3`.
The policy template/current policy are root-owned mode 0644; browser supervisor
and Return Home helper are root-owned mode 0755. No `build-img.sh`, image
verification, compression, export or USB-write stage was run. The old raw IMG
still has its 9 September timestamp, so the verified image and hashes below do
not contain this pending source change.

Deferred Acer checks: boot Online, confirm one configured start page, visit a
blocked/internal destination, press Ctrl+Alt+R, confirm exactly one configured
page and retained login, then change `start_url` on `4TW-CONFIG`, reboot, and
confirm both launch and allowlist change without rebuilding. Restore the normal
4thewords settings afterward. These physical checks have not been claimed.

The current deliverable is `artifacts/4TW-OS_RELEASE.img`
(17,179,869,184 bytes). It was built once by the canonical four-stage Release
workflow and inspected from the actual final IMG. It includes the
Windows-owned/no-write RTC policy and the dual-mode runtime source through its
9 September build. The keyboard-backlight source change below is intentionally
not in this IMG yet.

Final SHA-256:

```text
b8b1a10766bc71166f9299f68680c08e980d8ba302ce8390518d3f4e19db9a53
```

The copy in `%USERPROFILE%\Downloads\4TW-OS\` was independently hashed after
export and matches this value.

## Compressed public artifact

The existing verified raw IMG above was compressed directly, without an IMG
rebuild, using:

```text
zstd -T0 -10 --force 4TW-OS_RELEASE.img -o 4TW-OS_RELEASE.img.zst.partial
```

The temporary stream passed `zstd --test` before publication. The final
compressed artifact is 1,457,909,845 bytes (1.36 GiB), which is strictly below
2,147,483,648 bytes by approximately 658 MiB. Its SHA-256 is:

```text
c7e94459d727650406dc39750960e37f5b32ab76d93dcd511bc13e8b42abe89f
```

The file was copied once to
`%USERPROFILE%\Downloads\4TW-OS\4TW-OS_RELEASE.img.zst`; Windows `Get-FileHash`
returned the same value. Its adjacent `.sha256` file names the compressed file,
and `VERIFICATION.txt` records the native integrity and post-copy checks. The
raw IMG remains available inside native WSL. This compressed artifact contains
the 9 September runtime described above, not the pending keyboard-backlight
source change.

Targeted release-builder tests passed for missing-host-dependency declaration,
valid compression, corrupt-stream rejection, raw-hash stale-output rejection,
the strict 2 GiB boundary, interrupted compression and export resume, Windows
paths containing spaces, successful and mismatched post-copy hashing, ZIP
checkouts without Git metadata, and absence of a hard-coded username. Modified
shell scripts passed `bash -n` and ShellCheck; modified PowerShell passed parser
and launcher tests.

## Pending keyboard-backlight change - configured rootfs only

On 11 September, the source was synced to the existing native WSL build and
the canonical `configure` stage was run. It completed with the existing
package cache and explicitly stopped after configured-rootfs validation; no
`image` or `verify` stage was invoked, and the verified IMG above was not
replaced.

The configured rootfs passed:

- 21 helper tests, including standard keyboard-LED selection, rejection of
  Caps Lock/mail LEDs, discrete and proportional stepping, zero/Off clamping,
  unavailable hardware, fixed diagnostic output, config validation and
  rejection of arbitrary operations;
- Sway's own syntax validator for the shared, Online and Offline configs;
- exact sudo allow checks for keyboard `up`/`down` and deny checks for `off`,
  `status`, extra arguments, shells and general commands;
- all existing rootfs, RTC, timezone, dual-mode, portability, FocusWriter and
  Firefox policy/navigation regression checks.

Inspection confirmed the installed Ubuntu kernel is
`linux-image-generic 7.0.0-31.31`; its in-tree `acer_wmi.ko.zst` is PKCS#7
signed. `brightnessctl` is not installed, no package manifest or Secure Boot
builder changed, and no third-party Acer module was added. Exact implementation
and deferred physical checks are in `docs/KEYBOARD-BACKLIGHT.md`.

## RTC no-write validation - final IMG

The complete `configure` stage assembled the runtime using the existing package
cache, after which `build-img.sh` created one new raw image and
`verify-img.sh` mounted and inspected that exact image. No build step executed a
hardware-clock operation on WSL or Windows.

Hardware RTC policy:

```text
Owner: host Windows installation (normal local-time RTC convention)
4TW-OS reads RTC: yes, once at boot through read-only sysfs attributes
4TW-OS writes RTC: no configured runtime or shutdown path
chrony rtcsync: disabled
RTC shutdown writeback: disabled and known save units masked
Network system-clock sync: enabled in Online mode
```

| Check against configured `.work/rootfs/` | Result |
| --- | --- |
| Chrony configuration | Network source directives and `makestep` retained; no active RTC sync/calibration directive under `/etc/chrony/` |
| Chrony device access | `/etc/systemd/system/chrony.service.d/4tw-no-rtc.conf` resets the packaged `char-rtc rw` allowance with a closed device policy |
| Boot-time RTC import | `/usr/local/lib/4tw/rtc_clock.py` reads `rtc*/date` and `rtc*/time`, converts with `/etc/localtime`, and sets only `CLOCK_REALTIME` |
| Boot ordering | `4tw-configure.service` applies manual/last-known/UTC zoneinfo before calling the RTC import, before either Online networking or Offline FocusWriter startup |
| RTC maintenance state | `/etc/adjtime` absent |
| Timezone application | `/usr/local/lib/4tw/appliance.py` validates installed IANA data and atomically changes `/etc/localtime` plus `/etc/timezone`; no clock utility or RTC state change |
| RTC-save services | `/etc/systemd/system/hwclock.service`, `hwclock-save.service` and `systemd-hwclock-save.service` all masked to `/dev/null` |
| Shutdown/custom hooks | Active runtime, systemd, NetworkManager, init and system-shutdown paths contain no known hardware-clock writer |
| Suspend/resume scope | No kiosk shortcut; logind ignores lid, suspend and hibernate keys, so no normal appliance suspend/resume path is configured |
| Regression gate | `tests/check-rtc-policy.py` passes against configured rootfs and is called by both `configure-rootfs.sh` and future `verify-img.sh` |

## Final IMG inspection

The current image was attached as a **read-only loop device**, not flashed to a
drive. `artifacts/verify-img.log` records these checks:

| Check | Result |
| --- | --- |
| GPT, primary/backup tables | Valid; 4 partitions in one 16 GiB image |
| Partition 1 | 256 MiB FAT32, EFI System Partition, `4TW-EFI` |
| Partition 2 | 11,774 MiB ext4, `4TW-ROOT`, about 8.5 GiB free |
| Partition 3 | 256 MiB FAT32, `4TW-CONFIG` |
| Partition 4 | Approximately 4.0 GiB FAT32, `4TW-WRITING` |
| Filesystem checks | ext4 and all three FAT filesystems pass read-only fsck |
| CONFIG writable | A byte-for-byte copy of partition 3 accepts file creation; final IMG remains unmodified by this test |
| WRITING writable | A sparse byte-for-byte copy of partition 4, mounted with production ownership/restrictions, permits kiosk UID 1000 to create and rename files |
| Model/base | `/etc/4tw-release`: `MODEL=Release`; Ubuntu 26.04 amd64 |
| Removable boot path | `EFI/BOOT/BOOTX64.EFI`, accompanying signed GRUB and MokManager |
| Shim | Microsoft Windows UEFI Driver Publisher / Microsoft UEFI CA 2011 signature listed |
| GRUB and kernel | Canonical Secure Boot Signing (2022 v1) signatures listed |
| Boot binary integrity | EFI copies byte-match packaged files; dpkg verification of signed shim/GRUB/kernel packages passes |
| Kernel/initramfs | Correct files exist and GRUB selects the image's exact root UUID |
| Boot menu | Exactly `4TW Online` and `Offline Typewriter`; Online default; visible five-second timeout; exact `4tw.mode=online/offline` parameters |
| Boot default config | GRUB locates `4TW-CONFIG`, reads `4tw-boot.cfg` before the fixed timeout, maps only `offline` to Offline and otherwise falls back Online; both entries remain selectable |
| Boot editing/console | GRUB command/edit access remains password-locked; the two appliance entries are unrestricted for normal selection |
| Logo | Installed PNG byte-matches the original BCLD asset and is present inside initramfs |
| Firefox launch | Online only: one fixed invocation, `--kiosk`, one positional URL, persistent profile, launcher lock |
| Website policy in the existing IMG | Native WebsiteFilter blocks all URLs except its then-static HTTPS 4thewords allowlist; the pending source makes this boot-configurable |
| Sway modes | One shared control-only config plus one fixed Online launcher or one fixed Offline launcher; no generic desktop includes |
| Kiosk controls | The same four fixed global battery, brightness and shutdown commands are present in both modes |
| Privilege scope | Exact poweroff, brightness up/down, Wi-Fi retry and Offline-transition commands; arguments and general sudo commands are rejected |
| Services/applications | No SSH server, terminal emulator, file manager, desktop environment, display manager, Snap daemon or application launcher installed |
| Wi-Fi | NetworkManager is not globally enabled; Online starts it explicitly, restores Wi-Fi and uses a 12-second association bound; Ethernet and wait-online remain disabled |
| Wi-Fi failure | Fixed overlay exposes only Retry Wi-Fi, Offline Typewriter and Shut Down; no terminal/launcher/input field; Retry is asynchronous and the launcher closes the prompt only after root-owned status reports success; Offline is never automatic |
| Offline networking | Mode helper stops automatic timezone lookup, NetworkManager and chrony before mounting WRITING; Offline mode never invokes Firefox |
| FocusWriter | Ubuntu 1.9.0 package and qt6-wayland installed; one document argument; exact native main window forced fullscreen; dialogs not matched by the rule |
| Document flow | Newest eligible `.txt` selected; README/hidden/system/lock/temp/recovery files excluded; otherwise a real timestamped Draft is atomically created |
| FocusWriter storage | Default format `txt`, Save/Open location `/writing/Drafts`, persistent emergency recovery state; Ctrl+S accurately documented as required for normal saves |
| WRITING mount | FAT32 by exact UUID at `/writing`, `noauto,nofail,noexec,nodev,nosuid,uid=1000,gid=1000`; absent from Online mounts |
| Credentials/test data | No Wi-Fi credentials, populated runtime Firefox profile, test profile or automation flags in the image |
| Flash writes | RAM transient directories/logs/cache; no USB swap; normal profile persistence |
| GPU preference | Internal-panel DRM selection is enabled; offload variables are cleared; ambiguous layouts fall back safely |
| NVIDIA runtime PM | Fixed boot helper applies only normal `power/control=auto`; no force-off/removal or proprietary driver |
| CPU policy | `balance_power` EPP and modern pstate `powersave` are selected only when advertised |
| USB autosuspend | Storage, HID/input and networking are explicitly excluded |
| Firefox writes/graphics | RAM cache parent and five-minute recovery interval; persistent profile retained; hardware acceleration not disabled |
| Background work | Package backup, ext4 scrub, MOTD news and Ubuntu Pro units are masked and documented |
| Build cache | No package archives or external build-cache directory in the image |
| Final IMG RTC policy | `/etc/adjtime` is absent; Chrony is denied the RTC device and known hardware-clock save units are masked |
| Local timezone fallback | `/etc/localtime` links to `/usr/share/zoneinfo/Etc/UTC`; `/etc/timezone` is `Etc/UTC` |
| Final IMG network time | Chrony is installed/enabled for Online, retains network sources and `makestep`, and has no active RTC-sync/calibration directive |
| Automatic timezone | Connectivity-gated, sandboxed `4tw-timezone-auto.service`, ten-second unit bound and four-second HTTPS provider timeout |
| Location privacy | Single-field `https://ipapi.co/timezone/`; redirects/JSON/HTML/invalid UTF-8/oversized responses rejected; GeoClue is not installed |
| Last-known state | Fresh IMG has no stale `/var/lib/4tw/timezone`; successful changed automatic results can persist there |
| Manual override | `timezone=<validated IANA name>` bypasses the provider; default CONFIG is `timezone=auto` |

`sgdisk` notes that the final partition ends at the last GPT-usable sector rather than a 2048-sector boundary. This is not a filesystem error; no partition encryption tool is used. `sbverify` notes ordinary PE section gaps in packaged shim/MokManager; their signed bytes are unchanged.

## Pre-image runtime tests

`tests/test_helpers.py`: **21 tests passed**, covering capacity-only/missing batteries, power/current conversions, measured-rate runtime estimates, dGPU states, internal-panel GPU selection, conservative NVIDIA/CPU/USB policy, invalid fields, LCD and keyboard-light steps/clamps, safe keyboard-LED selection, unavailable-hardware diagnostics, integer sysfs writes, URL validation, Base64 validation, duplicate/unknown keys, validated timezone/keyboard-light configuration and shell-like text treated only as data.

`tests/test_timezone.py`: **8 tests passed**, covering the fixed HTTPS endpoint and four-second timeout, one minimal request, rejected redirects, provider timeout/unavailability, malformed JSON/HTML/multiple lines/invalid UTF-8/oversized responses, installed-zone validation, direct zoneinfo-file application without a clock command, last-known/UTC startup fallback, unchanged-state write avoidance, invalid-response state preservation, one-attempt-per-boot behaviour, and proof that manual mode never invokes the provider.

`tests/test_rtc_clock.py`: **6 tests passed**, covering standard RTC sysfs values, missing/malformed/implausible data, local-wall-clock to UTC conversion, fixed Linux `CLOCK_REALTIME` setting, failure without a setter call, and absence of an RTC device/command execution path.

`tests/check-rtc-policy.py`: **14 configured-rootfs checks passed**, covering Chrony directives/network time/device denial, prevention of later RTC-device re-allowance, explicit RTC-save masks, active runtime/shutdown hooks, absent `/etc/adjtime`, read-only RTC import ordering, and clock-command-free timezone application.

`tests/test_dual_mode.py` passed, covering valid and malformed kernel-mode
selection, fixed/bounded NetworkManager commands, Offline service stopping and
WRITING mounting, newest-document selection, exclusion handling, persistent
timestamped Draft creation, exact two-entry GRUB output, safe Online fallback,
CONFIG-before-timeout ordering and GRUB syntax validation.

`tests/test_build_portability.py`: **14 tests passed**, covering explicit,
sudo, WSL-default and unambiguous account selection; rejected root/unknown/
ambiguous users and unsafe or Windows-backed homes; WSL configuration parsing;
source and destination paths containing spaces; byte-identical project-local
logo copying; clear missing-logo failure; silent missing optional cache;
copy-only/ignore-existing `.deb` cache seeding; generated-directory exclusion;
stale source removal without deleting generated build/cache data;
and absence of original-developer paths from source. All build `.sh` files also
passed `bash -n`. These build-host-only tests did not alter the configured
rootfs or final IMG.

`systemd-analyze verify` passed for `4tw-configure.service`, `4tw-timezone-auto.service`, `chrony.service` and `NetworkManager.service` against the configured Ubuntu rootfs (with only the unrelated man-page existence check disabled).

Sway's own validator passed for the shared, Online and Offline configurations.
The installed FocusWriter package was launched under headless Sway with native
Wayland app ID `focuswriter`, exact title `FocusWriter`, and Sway
`fullscreen_mode=1`; its temporary document/settings/recovery data was not
shipped. `visudo` passed. Running `sudo -l` as the kiosk account allowed only
the intended fixed commands and rejected shell access, general `systemctl`,
brightness default-setting and extra arguments.

The actual installed Firefox was exercised using a temporary profile and build-only Marionette flags:

- Every configured enterprise policy was accepted and active.
- Exactly one initial tab loaded `https://4thewords.com/`, with title “4thewords - Fight Monsters by Writing | Gamified Writing App”.
- A clicked test link to `https://example.com/4tw-link-test` reached Firefox's `blockedByPolicy` error, not the external page.
- Direct navigation to `https://example.org/4tw-direct-test` was likewise blocked.
- TLS bypass was not enabled (`acceptInsecureCerts=false`).
- The temporary profile/metadata and debugging flags were removed/excluded afterwards.

See `artifacts/browser-smoke.json` and `firefox-smoke.log`. Headless Firefox does not provide a meaningful physical fullscreen check; fullscreen was checked separately in the VM. WSL headless tests reported host user-namespace/framebuffer limitations; no sandbox-disable flags were added to the image.

## Isolated VM checks

### Final dual-mode IMG

The final dual-mode IMG booted twice using Ubuntu OVMF's Microsoft-key Secure
Boot template and disposable disk snapshots. Its serial console showed exactly
`4TW Online` and `Offline Typewriter`, with Online highlighted and a visible
countdown from five seconds. The untouched default reached the branded Sway
background and only the fixed Retry Wi-Fi / Offline Typewriter / Shut Down
prompt, as expected with no credentials and no emulated NIC
(`vm-dual-default-online-ready.png`).

On the second snapshot, Down/Enter selected the real Offline GRUB entry before
timeout. The guest reached the centred Plymouth logo, mounted WRITING, created
and opened `/writing/Drafts/Draft-2026-09-08-1327.txt`, then displayed
FocusWriter fullscreen (`vm-dual-offline-focuswriter.png`). Ctrl+Alt+B displayed
the expected no-battery/no-dGPU overlay above FocusWriter
(`vm-dual-offline-battery.png`). Alt+F4 left the fullscreen typewriter intact
and exposed no shell or desktop (`vm-dual-offline-after-alt-f4.png`).
Ctrl+Alt+Delete then shut the VM down and removed its QMP socket, confirming
complete power-off. Snapshot writes were discarded; the verified base IMG was
not altered.

The QEMU guest had no network or Acer battery/backlight hardware. The fixed
same-boot Wi-Fi-failure-to-Offline command path is statically verified, but its
button was not clicked in this VM run. Real Wi-Fi success and physical device
behavior remain Acer tests. These screenshots preceded the final targeted
`4tw-online` retry-monitor correction; the visible prompt and all boot/session
components are unchanged. The corrected helper was instead revalidated in the
configured rootfs, installed as the only file changed in the existing IMG, and
then confirmed by the complete real-image verifier. No second complete image
was built.

### Earlier single-mode regression evidence

QEMU 10.2.1 used Ubuntu OVMF's **Microsoft-key Secure Boot template**, SMM enabled, the removable USB boot path, and a disposable disk snapshot. No host/internal disk was exposed. No guest Wi-Fi adapter was emulated, so the booted Firefox correctly showed its connection-error page for **4thewords.com**, with no address bar, tabs, taskbar or desktop UI.

Observed on the actual image:

- Ubuntu EFI chain reached the correctly centred Plymouth logo and then fullscreen Firefox.
- Ctrl+Alt+B displayed “Battery information unavailable” above Firefox, appropriate for a VM without a battery; it then disappeared automatically.
- The enhanced notification also displayed `dGPU: unavailable`, appropriate for a VM without a PCI NVIDIA display device.
- Ctrl+Alt+Right displayed “Brightness control unavailable”, appropriate for a VM without a laptop backlight.
- Alt+F4 did not close Firefox or expose a shell/desktop.
- Ctrl+Alt+Delete powered the VM completely off.
- QEMU's emulated physical power-button event also powered the VM completely off.

Screenshots include `vm-first-boot.png`, `vm-kiosk.png`, `vm-battery-4s.png`, `vm-battery-7s.png`, `vm-brightness-4s.png` and `vm-after-alt-f4.png`. Under software CPU emulation the helpers needed several seconds to start; early screenshots preceded the notification. A separate headless Sway/Mako test confirmed that the notification list became populated and then empty after timeout (`test-notifications.log`). No notification-code change was needed.

The slow VM exposed an overly short 5-second CONFIG-device discovery deadline. This was corrected to **30 seconds in the existing IMG's fstab and future builder output**, without downloading packages, reassembling partitions, or creating a second complete IMG. The previous fstab is retained in `artifacts/fstab-before-timeout-fix.txt`; the final one is in `fstab-final.txt`. The correction concerns USB-device discovery, not Ethernet waiting. Image inspection and checksum generation are repeated after that targeted edit.

The power-optimised image passed read-only inspection, booted into fullscreen Firefox under Microsoft-key OVMF (`vm-power-battery-4s.png`), retained the kiosk after Alt+F4 (`vm-power-after-escape.png`), and powered off through Ctrl+Alt+Delete. Its Windows copy independently matched the final SHA-256 above. The VM had no network adapter; this does not verify real Wi-Fi association. BCLD remained unchanged in the final Git diff.

The UTC/timezone image also booted from the signed removable path under Microsoft-key OVMF with no emulated NIC. It reached the centred 4TW-OS logo and then the fullscreen Firefox 4thewords offline page; the absence of connectivity did not delay or prevent kiosk startup. Alt+F4 left the kiosk intact (`vm-timezone-after-escape-10s.png`), and Ctrl+Alt+Delete powered the VM off completely. The Windows IMG copy independently matched the final SHA-256 above. The no-network VM deliberately could not exercise a real public-IP timezone response.

## Exact dual-mode implementation in the final IMG

| Responsibility | Runtime file or setting |
| --- | --- |
| Pre-boot choice | `/boot/grub/grub.cfg`; two menu entries pass `4tw.mode=online` or `4tw.mode=offline` |
| Windows default override | `4TW-CONFIG/4tw-boot.cfg`, located by FAT label and read before the fixed five-second timeout |
| Mode validation/configuration | `/usr/local/lib/4tw/appliance.py` and `/usr/local/sbin/4tw-configure` |
| Shared appliance controls | `/etc/4tw/sway.conf` |
| Online session | `/etc/4tw/sway-online.conf` and `/usr/local/libexec/4tw-online` |
| Wi-Fi failure actions | `4tw-retry-wifi`, `4tw-switch-offline`, `4tw-enter-offline`, `4tw-poweroff`; exact sudo rules in `/etc/sudoers.d/4tw-kiosk` |
| Offline session | `/etc/4tw/sway-offline.conf` and `/usr/local/libexec/4tw-typewriter` |
| Offline network stop / WRITING mount | `enter_offline()` in `/usr/local/lib/4tw/appliance.py`; exact `/writing` UUID/options in `/etc/fstab` |
| Document selection/creation | `recent_writing_document()` and `ensure_writing_document()` in `/usr/local/lib/4tw/appliance.py` |
| FocusWriter defaults/recovery | runtime QSettings generated by `4tw-typewriter`; persistent `XDG_DATA_HOME=/home/kiosk/.local/share` for FocusWriter's application/recovery data |

## RTC/timezone implementation in the final IMG

| Responsibility | Runtime file or setting |
| --- | --- |
| Windows-owned local RTC | `/etc/adjtime` absent; no Linux RTC-maintenance state |
| Boot-time read | `/usr/local/lib/4tw/rtc_clock.py`, called from `configure_runtime()` after timezone selection |
| NTP system-clock synchronization | enabled `chrony.service`; network sources and `makestep` retained; active RTC directives removed |
| Chrony RTC isolation | `/etc/systemd/system/chrony.service.d/4tw-no-rtc.conf` |
| Shutdown/save isolation | masked `/etc/systemd/system/{hwclock,hwclock-save,systemd-hwclock-save}.service` |
| Config validation and last-known logic | `/usr/local/lib/4tw/appliance.py` |
| Automatic service | `/etc/systemd/system/4tw-timezone-auto.service` |
| Connectivity trigger | `/etc/NetworkManager/dispatcher.d/50-4tw-timezone` |
| Provider isolation/mapping | `/etc/4tw/timezone-provider.json` and `/usr/local/lib/4tw/timezone_provider.py`; provider returns the IANA name directly, which is checked against installed `tzdata` |
| Last-known timezone | `/var/lib/4tw/timezone`, written only after a successful changed automatic result |
| Manual override | `timezone=` in the writable `4TW-CONFIG/4tw.cfg`; valid IANA values suppress all provider calls |

## Still requires the physical Acer

These are **not claimed as hardware-verified**:

- Firmware Secure Boot acceptance under the Acer's actual trusted/revoked-key state and F12 boot menu.
- Five-second physical boot-menu timing and changing the default through the
  flashed USB's `4TW-CONFIG/4tw-boot.cfg`.
- Configuration partition mounting and real Wi-Fi association, including that network's security mode and all three fixed failure-prompt buttons.
- Full 4thewords rendering, login, writing/save/sync, audio, and any supporting-domain requirements.
- Clicked external-link blocking in the actual logged-in workflow.
- Actual Wi-Fi/radio disablement in Offline mode; same-boot transition from a
  failed real Wi-Fi connection; return to enabled Wi-Fi on the next Online boot.
- FocusWriter typing, Ctrl+S/Save As/Open dialogs, recent Windows-created file
  selection, recovery after an unclean stop, clean FAT unmount, and Windows 11
  visibility/read/write of `4TW-WRITING` on the SanDisk.
- Real battery percentage/status/power/runtime values.
- Actual panel brightness, default 50%, 10–100% limits, both brightness directions.
- Physical keyboard shortcut operation, clean Ctrl+Alt+Delete shutdown and the laptop power button.
- Integrated/discrete GPU selection, runtime power state and battery life.
- Secure Boot/runtime boot of this new launcher-built IMG on the physical Acer.
- Physical Acer RTC behavior, including a 15+ minute Chrony run, repeated Online 4TW -> Windows clock checks and Offline Typewriter -> Windows clock checks after manually removing `RealTimeIsUniversal`.
- Successful public-IP timezone detection on the Acer's real Wi-Fi; correct Darwin/Adelaide/other-state results; VPN/proxy behaviour and DST display.

After flashing, fill in only the USB's `4tw.cfg`, boot with Secure Boot enabled, complete these checks plus the Darwin/manual/travel checklist in `TIMEZONE.md`, and always use clean shutdown before unplugging. The USB is unencrypted and must not be treated as protection against physical tampering.

## Windows progress-feedback verification

`tests/test-windows-progress.ps1` exercises a real ten-second quiet child,
continuous-output child, success, exit-code 27 failure and a compression-like
quiet interval. It also verifies real byte-count copy/hash progress, the three
existing-IMG choices, the resumable failure wording, and the single child-start
site. The existing Windows launcher and cleanup suites remain regression tests.
Shell syntax checks cover the fixed-purpose IMG-conflict helper and existing
build wrappers. These presentation/static tests do not build or modify an IMG.
