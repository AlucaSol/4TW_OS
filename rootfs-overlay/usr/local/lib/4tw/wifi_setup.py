"""Loopback-only Wi-Fi setup UI, temporary connection test, and config editor."""
import base64
import binascii
from dataclasses import dataclass
import hashlib
import html
from http.server import BaseHTTPRequestHandler, HTTPServer
import os
from pathlib import Path
import re
import secrets
import subprocess
import threading
import time
from urllib.parse import parse_qs

from appliance import NETWORK_TEST_UUID, nm_keyfile

SETUP_HOST = "127.0.0.1"
SETUP_PORT = 48771
CONFIG_PATH = Path("/config/4tw.cfg")
CANDIDATE_PATH = Path("/run/NetworkManager/system-connections/4tw-wifi-test.nmconnection")
ACTION_PATH = Path("/run/4tw/wifi-setup-action")
TEST_TIMEOUT = 18
MAX_REQUEST_BYTES = 4096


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
        text = path.read_text(encoding="utf-8-sig")
        ssid, psk = _wifi_values(text)
        ssid_text = ssid.decode("utf-8")
        if not ssid and not psk:
            return None
        return validate_credentials(ssid_text, psk)
    except (OSError, ValueError, UnicodeError):
        return None


def resolve_candidate(ssid_text, entered_psk, saved):
    if entered_psk == "" and saved is not None and ssid_text == saved.ssid_text:
        entered_psk = saved.psk
    elif entered_psk == "":
        raise ValueError("Enter the Wi-Fi password. A blank password only keeps the saved password for the current network.")
    return validate_credentials(ssid_text, entered_psk)


def credential_fingerprint(credentials):
    return hashlib.sha256(credentials.ssid + b"\0" + credentials.psk.encode("utf-8")).hexdigest()


def update_wifi_config(credentials, path=CONFIG_PATH, sync=os.sync):
    """Atomically replace only the two Wi-Fi values and preserve every other line."""
    raw = path.read_bytes()
    had_bom = raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8-sig")
    if len(raw) > 16384:
        raise ValueError("Configuration is too large")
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
            return WifiTestResult(True, "success",
                                  f'Wi-Fi connection successful. Connected to: {credentials.ssid_text}')
        diagnostic = ((result.stderr if result is not None else "") or "").lower()
        if "not found" in diagnostic or "no network" in diagnostic or "ssid" in diagnostic and "not" in diagnostic:
            code = "not-found"
            message = "Network not found. Check the Wi-Fi name or whether the network is in range."
        elif "secret" in diagnostic or "password" in diagnostic or "authentication" in diagnostic:
            code = "authentication"
            message = "Authentication failed or could not be confirmed. Check the password."
        else:
            code = "failed"
            message = f'Unable to connect to "{credentials.ssid_text}". Check the name, password, and signal range.'
        cleanup_candidate(runner, candidate_path)
        return WifiTestResult(False, code, message)
    except subprocess.TimeoutExpired:
        cleanup_candidate(runner, candidate_path)
        return WifiTestResult(False, "timeout", "Connection test timed out. The network may be weak or unavailable.")
    except OSError:
        cleanup_candidate(runner, candidate_path)
        return WifiTestResult(False, "unavailable", "Wi-Fi unavailable. The wireless adapter may be unavailable.")


class SetupState:
    def __init__(self, config_path=CONFIG_PATH, tester=test_wifi, updater=update_wifi_config,
                 cleanup=cleanup_candidate, system_action=None):
        self.config_path = config_path
        self.saved = read_saved_credentials(config_path)
        self.form_ssid = self.saved.ssid_text if self.saved else ""
        self.tester = tester
        self.updater = updater
        self.cleanup = cleanup
        self.tested_fingerprint = None
        self.tested_credentials = None
        self.message = ""
        self.message_kind = ""
        self.pending = None
        self.csrf = secrets.token_urlsafe(32)
        self.system_action = system_action or schedule_system_action

    def candidate(self, ssid, password):
        if password == "" and self.tested_credentials is not None and ssid == self.tested_credentials.ssid_text:
            return self.tested_credentials
        return resolve_candidate(ssid, password, self.saved)

    def save(self, credentials):
        self.updater(credentials, self.config_path)
        self.saved = credentials
        self.form_ssid = credentials.ssid_text
        self.cleanup()


def schedule_system_action(action):
    commands = {
        "reboot": ["/usr/bin/systemctl", "reboot"],
        "poweroff": ["/usr/local/sbin/4tw-poweroff"],
    }
    command = commands[action]
    ACTION_PATH.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    ACTION_PATH.write_text(action + "\n", encoding="ascii")
    ACTION_PATH.chmod(0o644)

    def invoke():
        time.sleep(1)
        subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, check=False, timeout=15)
    threading.Thread(target=invoke, daemon=True).start()


def _page(state, *, confirmation=None):
    if confirmation is not None:
        token, action = confirmation
        verb = "save and restart" if action == "restart" else "save"
        return f"""<!doctype html><html><head><meta charset=utf-8><title>Confirm Wi-Fi settings</title>
<style>body{{font:20px sans-serif;max-width:700px;margin:8vh auto;padding:2rem;background:#111;color:#eee}}button{{font-size:1em;padding:.7em;margin:.4em}}</style></head>
<body><h1>Settings not tested</h1><p>These Wi-Fi settings have not been successfully tested.</p>
<p>Save them anyway?</p><form method=post action=/action>
<input type=hidden name=csrf value="{state.csrf}"><input type=hidden name=pending value="{token}">
<button name=action value=confirm-save>Save Anyway</button><button name=action value=back>Go Back</button>
</form><p>The selected action will {verb}.</p></body></html>"""
    ssid = html.escape(state.form_ssid, quote=True)
    message = html.escape(state.message)
    status = "TESTED SUCCESSFULLY" if state.tested_fingerprint else "UNTESTED"
    return f"""<!doctype html><html><head><meta charset=utf-8><title>4TW-OS Wi-Fi Setup</title>
<style>body{{font:20px sans-serif;max-width:760px;margin:4vh auto;padding:2rem;background:#101418;color:#f5f5f5}}label{{display:block;margin-top:1em}}input{{box-sizing:border-box;width:100%;font-size:1em;padding:.6em}}button{{font-size:1em;padding:.7em;margin:.7em .4em 0 0}}.status{{font-weight:bold;color:#ffd65a}}.success{{color:#83e28b}}.error{{color:#ff9b9b}}</style></head>
<body><h1>4TW-OS Wi-Fi Setup</h1><p>Enter Wi-Fi details, test them, then save when ready.</p>
<form id=wifi method=post action=/action autocomplete=off><input type=hidden name=csrf value="{state.csrf}">
<label>Wi-Fi name (SSID):<input id=ssid name=ssid maxlength=128 required value="{ssid}"></label>
<label>Wi-Fi password:<input id=password name=password type=password maxlength=128 autocomplete=new-password placeholder="Leave blank to keep the current saved password"></label>
<p id=test-status class=status>{status}</p><p class="{html.escape(state.message_kind)}">{message}</p>
<button name=action value=test>Test Wi-Fi</button><button name=action value=save>Save Wi-Fi Settings</button>
<button name=action value=restart>Save and Restart Online</button><button name=action value=shutdown formnovalidate>Shut Down</button>
</form><script>const s=document.getElementById('test-status');for(const id of ['ssid','password']){{document.getElementById(id).addEventListener('input',()=>{{s.textContent='UNTESTED';s.className='status';}});}}</script>
</body></html>"""


class SetupHandler(BaseHTTPRequestHandler):
    server_version = "4TW-WiFi-Setup"

    def log_message(self, _format, *_arguments):
        # Requests can contain credentials; never send HTTP details to logs.
        return

    def _headers(self, status=200, content_type="text/html; charset=utf-8", length=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Pragma", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
        if length is not None:
            self.send_header("Content-Length", str(length))
        self.end_headers()

    def _send(self, page, status=200):
        body = page.encode("utf-8")
        self._headers(status, length=len(body))
        self.wfile.write(body)

    def _valid_host(self):
        return self.headers.get("Host", "") == f"{SETUP_HOST}:{SETUP_PORT}"

    def do_GET(self):
        if not self._valid_host():
            self._send("Invalid request", 400)
        elif self.path == "/healthz":
            body = b"ok\n"
            self._headers(200, "text/plain; charset=utf-8", len(body))
            self.wfile.write(body)
        elif self.path == "/":
            self._send(_page(self.server.state))
        else:
            self._send("Not found", 404)

    def do_POST(self):
        state = self.server.state
        if not self._valid_host() or self.path != "/action":
            self._send("Invalid request", 400)
            return
        try:
            length = int(self.headers.get("Content-Length", "-1"))
        except ValueError:
            length = -1
        if not 0 <= length <= MAX_REQUEST_BYTES or not self.headers.get("Content-Type", "").startswith("application/x-www-form-urlencoded"):
            self._send("Invalid request", 400)
            return
        try:
            fields = parse_qs(self.rfile.read(length).decode("utf-8"), keep_blank_values=True,
                              strict_parsing=True, max_num_fields=10)
            single = {key: values[0] for key, values in fields.items() if len(values) == 1}
        except (UnicodeError, ValueError):
            self._send("Invalid request", 400)
            return
        if single.get("csrf") != state.csrf:
            self._send("Invalid request", 403)
            return
        action = single.get("action", "")
        if action == "shutdown":
            state.cleanup()
            state.system_action("poweroff")
            self._send("<h1>Shutting down safely...</h1>")
            return
        if action == "back":
            state.pending = None
            self._send(_page(state))
            return
        if action == "confirm-save":
            pending_id = single.get("pending", "")
            if state.pending is None or pending_id != state.pending[0] or time.monotonic() > state.pending[3]:
                self._send("Confirmation expired. Go back and try again.", 400)
                return
            _token, credentials, pending_action, _expiry = state.pending
            state.pending = None
            self._commit(state, credentials, pending_action)
            return
        if action not in {"test", "save", "restart"}:
            self._send("Invalid request", 400)
            return
        try:
            state.form_ssid = single.get("ssid", "")
            credentials = state.candidate(single.get("ssid", ""), single.get("password", ""))
        except ValueError as error:
            state.tested_fingerprint = None
            state.tested_credentials = None
            state.message, state.message_kind = str(error), "error"
            self._send(_page(state), 400)
            return
        fingerprint = credential_fingerprint(credentials)
        if action == "test":
            result = state.tester(credentials)
            state.tested_fingerprint = fingerprint if result.success else None
            state.tested_credentials = credentials if result.success else None
            state.message, state.message_kind = result.message, "success" if result.success else "error"
            self._send(_page(state))
            return
        if fingerprint != state.tested_fingerprint:
            state.tested_fingerprint = None
            state.tested_credentials = None
            token = secrets.token_urlsafe(24)
            state.pending = (token, credentials, action, time.monotonic() + 120)
            self._send(_page(state, confirmation=(token, action)))
            return
        self._commit(state, credentials, action)

    def _commit(self, state, credentials, action):
        try:
            state.save(credentials)
        except (OSError, ValueError):
            state.message, state.message_kind = "Wi-Fi settings could not be saved. The previous settings were kept.", "error"
            self._send(_page(state), 500)
            return
        state.message, state.message_kind = "Wi-Fi settings saved.", "success"
        if action == "restart":
            state.system_action("reboot")
            self._send("<h1>Wi-Fi settings saved</h1><p>Restarting to the normal boot menu...</p>")
        else:
            self._send(_page(state))


class SetupServer(HTTPServer):
    allow_reuse_address = False

    def __init__(self, state, address=(SETUP_HOST, SETUP_PORT)):
        if address[0] != SETUP_HOST:
            raise ValueError("Wi-Fi Setup must bind only to IPv4 loopback")
        self.state = state
        super().__init__(address, SetupHandler)


def serve():
    state = SetupState()
    server = SetupServer(state)
    try:
        server.serve_forever(poll_interval=0.25)
    finally:
        state.cleanup()
        server.server_close()
