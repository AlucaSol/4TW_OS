"""Fixed-purpose text Wi-Fi setup, runtime connection test and config editor."""
import base64
import binascii
from dataclasses import dataclass
import getpass
import hashlib
import os
from pathlib import Path
import re
import subprocess
import time

from appliance import (NETWORK_TEST_UUID, enter_offline, enter_online,
                       load_appliance_config, nm_keyfile)

CONFIG_PATH = Path("/config/4tw.cfg")
CANDIDATE_PATH = Path("/run/NetworkManager/system-connections/4tw-wifi-test.nmconnection")
TEST_TIMEOUT = 18


@dataclass(frozen=True)
class WifiCredentials:
    ssid_text: str
    ssid: bytes
    psk: str


@dataclass(frozen=True)
class WifiTestResult:
    success: bool
    code: str
    message: str


def validate_credentials(ssid_text, psk):
    if not isinstance(ssid_text, str) or not isinstance(psk, str):
        raise ValueError("Enter a Wi-Fi name and password.")
    if any(ord(character) < 32 or ord(character) == 127 for character in ssid_text + psk):
        raise ValueError("Wi-Fi details cannot contain control characters.")
    ssid = ssid_text.encode("utf-8")
    secret = psk.encode("utf-8")
    if not 1 <= len(ssid) <= 32:
        raise ValueError("The Wi-Fi name must contain 1 to 32 UTF-8 bytes.")
    if not (8 <= len(secret) <= 63 or re.fullmatch(r"[0-9a-fA-F]{64}", psk)):
        raise ValueError("The Wi-Fi password must contain 8 to 63 UTF-8 bytes.")
    return WifiCredentials(ssid_text, ssid, psk)


def _wifi_values(text):
    values = {}
    for line in text.lstrip("\ufeff").splitlines():
        key, separator, value = line.partition("=")
        key = key.strip()
        if separator and key in {"wifi_ssid_b64", "wifi_psk_b64"}:
            if key in values:
                raise ValueError("Duplicate Wi-Fi setting")
            values[key] = value.strip()
    try:
        ssid = base64.b64decode(values.get("wifi_ssid_b64", ""), validate=True)
        psk = base64.b64decode(values.get("wifi_psk_b64", ""), validate=True).decode("utf-8")
    except (ValueError, UnicodeError, binascii.Error) as error:
        raise ValueError("Saved Wi-Fi settings are invalid") from error
    return ssid, psk


def read_saved_credentials(path=CONFIG_PATH):
    try:
        with path.open("r", encoding="utf-8-sig") as handle:
            text = handle.read(16385)
        if len(text.encode("utf-8")) > 16384:
            return None
        ssid, psk = _wifi_values(text)
        ssid_text = ssid.decode("utf-8")
        if not ssid and not psk:
            return None
        return validate_credentials(ssid_text, psk)
    except (OSError, ValueError, UnicodeError):
        return None


def resolve_candidate(ssid_text, entered_psk, retained=None):
    if entered_psk == "" and retained is not None and ssid_text == retained.ssid_text:
        entered_psk = retained.psk
    elif entered_psk == "":
        raise ValueError("Enter the Wi-Fi password. A blank password can only keep the password for the same network.")
    return validate_credentials(ssid_text, entered_psk)


def credential_fingerprint(credentials):
    return hashlib.sha256(credentials.ssid + b"\0" + credentials.psk.encode("utf-8")).hexdigest()


def update_wifi_config(credentials, path=CONFIG_PATH, sync=os.sync):
    """Atomically replace only the two Wi-Fi values and preserve every other line."""
    with path.open("rb") as handle:
        raw = handle.read(16385)
    if len(raw) > 16384:
        raise ValueError("Configuration is too large")
    had_bom = raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8-sig")
    newline = "\r\n" if "\r\n" in text else "\n"
    replacements = {
        "wifi_ssid_b64": base64.b64encode(credentials.ssid).decode("ascii"),
        "wifi_psk_b64": base64.b64encode(credentials.psk.encode("utf-8")).decode("ascii"),
    }
    seen = set()
    output = []
    for line in text.splitlines():
        key, separator, _value = line.partition("=")
        key = key.strip()
        if separator and key in replacements:
            if key in seen:
                raise ValueError("Duplicate Wi-Fi setting")
            output.append(key + "=" + replacements[key])
            seen.add(key)
        else:
            output.append(line)
    for key in ("wifi_ssid_b64", "wifi_psk_b64"):
        if key not in seen:
            output.append(key + "=" + replacements[key])
    encoded = (("\ufeff" if had_bom else "") + newline.join(output) + newline).encode("utf-8")
    temporary = path.with_name("." + path.name + ".4tw-wifi-new")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    try:
        if os.path.lexists(temporary):
            temporary.unlink()
        descriptor = os.open(temporary, flags, 0o600)
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(encoded)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        try:
            directory = os.open(path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        except OSError:
            pass
        sync()
    except Exception:
        try:
            temporary.unlink()
        except OSError:
            pass
        raise


def _run(command, runner, timeout):
    return runner(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                  stderr=subprocess.PIPE, text=True, check=False, timeout=timeout)


def cleanup_candidate(runner=subprocess.run, candidate_path=CANDIDATE_PATH):
    for command in (
        ["/usr/bin/nmcli", "--wait", "1", "connection", "down", "uuid", NETWORK_TEST_UUID],
        ["/usr/bin/nmcli", "--wait", "1", "connection", "delete", "uuid", NETWORK_TEST_UUID],
    ):
        try:
            _run(command, runner, 1.2)
        except (OSError, subprocess.TimeoutExpired):
            pass
    try:
        candidate_path.unlink()
    except OSError:
        pass


def _write_candidate(credentials, path=CANDIDATE_PATH):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(nm_keyfile(credentials.ssid, credentials.psk, candidate=True))
        handle.flush()


def test_wifi(credentials, runner=subprocess.run, candidate_path=CANDIDATE_PATH,
              monotonic=time.monotonic, timeout=TEST_TIMEOUT):
    """Test an unsaved runtime keyfile; no password is ever a process argument."""
    deadline = monotonic() + timeout
    cleanup_candidate(runner, candidate_path)
    try:
        _write_candidate(credentials, candidate_path)
        commands = (
            (["/usr/bin/nmcli", "networking", "on"], 3),
            (["/usr/bin/nmcli", "radio", "wifi", "on"], 3),
            (["/usr/bin/nmcli", "connection", "load", str(candidate_path)], 3),
            (["/usr/bin/nmcli", "--wait", "15", "connection", "up", "uuid", NETWORK_TEST_UUID], 16),
        )
        result = None
        for command, command_timeout in commands:
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise subprocess.TimeoutExpired(command, timeout)
            result = _run(command, runner, max(0.1, min(command_timeout, remaining)))
            if result.returncode != 0:
                break
        if result is not None and result.returncode == 0:
            candidate_path.unlink()
            return WifiTestResult(
                True, "success",
                f"Wi-Fi connection successful.\n\nNetwork: {credentials.ssid_text}\n\n"
                "You can now save these settings and start Online mode.\n"
                "Internet access may require additional sign-in on captive-portal networks.")
        diagnostic = ((result.stderr if result is not None else "") or "").lower()
        if "not found" in diagnostic or "no network" in diagnostic or "ssid" in diagnostic and "not" in diagnostic:
            code = "not-found"
            message = "Network not found.\n\nCheck the Wi-Fi name and ensure the network is in range."
        elif "secret" in diagnostic or "password" in diagnostic or "authentication" in diagnostic:
            code = "authentication"
            message = "Unable to authenticate.\n\nCheck the password."
        else:
            code = "failed"
            message = "Unable to connect.\n\nCheck the network name, password and signal."
        cleanup_candidate(runner, candidate_path)
        return WifiTestResult(False, code, message)
    except subprocess.TimeoutExpired:
        cleanup_candidate(runner, candidate_path)
        return WifiTestResult(False, "timeout", "Connection test timed out.")
    except OSError:
        cleanup_candidate(runner, candidate_path)
        return WifiTestResult(False, "unavailable", "Wi-Fi unavailable.\n\nThe wireless adapter may be unavailable.")


class SetupState:
    def __init__(self, config_path=CONFIG_PATH, tester=test_wifi, updater=update_wifi_config,
                 cleanup=cleanup_candidate):
        self.config_path = config_path
        self.saved = read_saved_credentials(config_path)
        self.candidate = self.saved
        self.tester = tester
        self.updater = updater
        self.cleanup = cleanup
        self.tested_fingerprint = None
        self.message = ""

    def set_candidate(self, ssid, entered_password):
        retained = self.candidate if self.candidate is not None and ssid == self.candidate.ssid_text else self.saved
        credentials = resolve_candidate(ssid, entered_password, retained)
        self.candidate = credentials
        if credential_fingerprint(credentials) != self.tested_fingerprint:
            self.tested_fingerprint = None
        self.message = ""
        return credentials

    def test_current(self):
        if self.candidate is None:
            raise ValueError("Enter Wi-Fi settings first.")
        result = self.tester(self.candidate)
        self.tested_fingerprint = credential_fingerprint(self.candidate) if result.success else None
        self.message = result.message
        return result

    def is_tested(self):
        return (self.candidate is not None and self.tested_fingerprint ==
                credential_fingerprint(self.candidate))

    def save(self):
        if self.candidate is None:
            raise ValueError("Enter Wi-Fi settings first.")
        self.updater(self.candidate, self.config_path)
        self.saved = self.candidate
        self.cleanup()
        self.message = "Wi-Fi settings saved."


def transition_online(config_path=CONFIG_PATH):
    try:
        config = load_appliance_config(config_path)
    except (OSError, ValueError, UnicodeError):
        return False
    enter_online(config)
    return True


def transition_offline():
    return enter_offline()


def request_poweroff(runner=subprocess.run):
    try:
        runner(["/usr/local/sbin/4tw-poweroff"], stdin=subprocess.DEVNULL,
               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
               check=False, timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return True


def _read(input_fn, prompt):
    try:
        return input_fn(prompt)
    except (EOFError, KeyboardInterrupt):
        return None


def _edit_candidate(state, input_fn, password_fn, emit):
    default = state.candidate.ssid_text if state.candidate is not None else ""
    suffix = f" [{default}]" if default else ""
    ssid = _read(input_fn, f"Wi-Fi network name (SSID){suffix}:\n> ")
    if ssid is None:
        return False
    if ssid == "":
        ssid = default
    password_note = "Press Enter to keep the existing password." if (
        state.candidate is not None and ssid == state.candidate.ssid_text) else "Password is not displayed."
    try:
        password = password_fn(f"Wi-Fi password ({password_note})\n> ")
    except (EOFError, KeyboardInterrupt):
        return False
    try:
        state.set_candidate(ssid, password)
        state.message = "Settings entered. Choose Test Wi-Fi, Save, or Save and Start Online."
        return True
    except ValueError as error:
        state.message = str(error)
        emit(state.message)
        return False


def _confirm_untested(state, input_fn, emit):
    if state.is_tested():
        return True
    emit("These Wi-Fi settings have not been successfully tested.")
    answer = _read(input_fn, "Save anyway? [Y/N]\n> ")
    return answer is not None and answer.strip().lower() == "y"


def _cancel_menu(state, input_fn, emit, online_fn, offline_fn, poweroff_fn):
    while True:
        emit("\nCancel Wi-Fi Setup\n\n[O] Start Online with saved settings\n"
             "[F] Start Offline Typewriter\n[R] Return to Wi-Fi Setup\n[P] Power Off")
        choice = _read(input_fn, "> ")
        choice = "p" if choice is None else choice.strip().lower()
        if choice == "r":
            return False
        if choice == "o":
            state.cleanup()
            if online_fn():
                return True
            state.message = "Saved configuration is invalid. Return to setup and save valid settings."
            emit(state.message)
        elif choice == "f":
            state.cleanup()
            offline_fn()
            return True
        elif choice == "p":
            state.cleanup()
            poweroff_fn()
            return True
        else:
            emit("Choose O, F, R or P.")


def run_console(state=None, input_fn=input, password_fn=getpass.getpass, emit=print,
                online_fn=transition_online, offline_fn=transition_offline,
                poweroff_fn=request_poweroff):
    """Run the bounded-choice TTY interface; no text is ever executed."""
    state = state or SetupState()
    try:
        emit("\033[2J\033[H==================================================\n"
             "               4TW-OS Wi-Fi Setup\n"
             "==================================================")
        if state.saved is not None:
            emit("Saved Wi-Fi network: " + state.saved.ssid_text)
            emit("The saved password is never displayed.")
        while not _edit_candidate(state, input_fn, password_fn, emit):
            if _cancel_menu(state, input_fn, emit, online_fn, offline_fn, poweroff_fn):
                return
        while True:
            tested = "TESTED OK" if state.is_tested() else "UNTESTED"
            emit("\n--------------------------------------------------")
            emit("Network: " + state.candidate.ssid_text)
            emit("Status: " + tested)
            if state.message:
                emit("\n" + state.message)
            emit("\n[E] Enter/change Wi-Fi details\n[T] Test Wi-Fi\n"
                 "[S] Save settings\n[O] Save and Start Online\n"
                 "[C] Cancel\n[P] Power Off")
            choice = _read(input_fn, "> ")
            choice = "c" if choice is None else choice.strip().lower()
            if choice == "e":
                _edit_candidate(state, input_fn, password_fn, emit)
            elif choice == "t":
                try:
                    state.test_current()
                except ValueError as error:
                    state.message = str(error)
            elif choice in {"s", "o"}:
                if not _confirm_untested(state, input_fn, emit):
                    state.message = "Settings were not saved."
                    continue
                try:
                    state.save()
                except (OSError, ValueError):
                    state.message = "Wi-Fi settings could not be saved. The previous settings were kept."
                    continue
                if choice == "o":
                    if online_fn():
                        return
                    state.message = "Settings were saved, but Online mode could not start."
            elif choice == "c":
                if _cancel_menu(state, input_fn, emit, online_fn, offline_fn, poweroff_fn):
                    return
            elif choice == "p":
                state.cleanup()
                poweroff_fn()
                return
            else:
                state.message = "Choose E, T, S, O, C or P."
    finally:
        state.cleanup()
