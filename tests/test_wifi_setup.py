#!/usr/bin/python3
import base64
import http.client
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from urllib.parse import urlencode

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "rootfs-overlay/usr/local/lib/4tw"))
from appliance import NETWORK_TEST_UUID
from wifi_setup import (CANDIDATE_PATH, SETUP_HOST, SETUP_PORT, SetupServer, SetupState,
                        WifiCredentials, WifiTestResult, cleanup_candidate,
                        read_saved_credentials, test_wifi, update_wifi_config,
                        validate_credentials)


class Result:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


class WifiSetupTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.config = self.root / "4tw.cfg"
        self.config.write_text(
            "# keep this comment\nstart_url=https://4thewords.com/\n"
            "wifi_ssid_b64=\nwifi_psk_b64=\ntimezone=Australia/Brisbane\n"
            "allowed_extra_domains=cdn.example\nfuture_setting=preserve-me\n", encoding="utf-8")

    def tearDown(self):
        self.temporary.cleanup()

    def test_unicode_base64_and_unrelated_config_are_preserved(self):
        credentials = validate_credentials("Café 網路", "pässword世界")
        update_wifi_config(credentials, self.config, sync=lambda: None)
        text = self.config.read_text(encoding="utf-8")
        self.assertIn("start_url=https://4thewords.com/", text)
        self.assertIn("timezone=Australia/Brisbane", text)
        self.assertIn("future_setting=preserve-me", text)
        self.assertIn("wifi_ssid_b64=" + base64.b64encode("Café 網路".encode()).decode(), text)
        self.assertIn("wifi_psk_b64=" + base64.b64encode("pässword世界".encode()).decode(), text)
        saved = read_saved_credentials(self.config)
        self.assertEqual((saved.ssid_text, saved.psk), ("Café 網路", "pässword世界"))

    def test_invalid_form_data_is_rejected(self):
        for ssid, password in (("", "password1"), ("x" * 33, "password1"),
                               ("Network", "short"), ("bad\nname", "password1")):
            with self.assertRaises(ValueError):
                validate_credentials(ssid, password)

    def test_success_uses_runtime_keyfile_and_never_password_argument(self):
        commands = []
        candidate = self.root / "candidate.nmconnection"
        credentials = validate_credentials("NetworkA", "Example123")

        def runner(command, **_kwargs):
            commands.append(command)
            return Result()

        result = test_wifi(credentials, runner=runner, candidate_path=candidate,
                           monotonic=lambda: 1.0)
        self.assertTrue(result.success)
        self.assertTrue(candidate.is_file())
        self.assertEqual(candidate.stat().st_mode & 0o777, 0o600)
        self.assertIn("psk=Example123", candidate.read_text())
        flattened = "\n".join(" ".join(command) for command in commands)
        self.assertNotIn("Example123", flattened)
        self.assertIn(NETWORK_TEST_UUID, flattened)
        self.assertNotIn("Example123", result.message)

    def test_useful_failures_timeout_and_cleanup(self):
        credentials = validate_credentials("MissingNetwork", "Example123")
        candidate = self.root / "candidate.nmconnection"
        commands = []

        def missing_runner(command, **_kwargs):
            commands.append(command)
            if "up" in command:
                return Result(10, stderr="No network with SSID was found")
            return Result()

        result = test_wifi(credentials, runner=missing_runner, candidate_path=candidate,
                           monotonic=lambda: 1.0)
        self.assertEqual(result.code, "not-found")
        self.assertFalse(candidate.exists())
        self.assertGreaterEqual(sum("delete" in command for command in commands), 2)

        def auth_runner(command, **_kwargs):
            return Result(4, stderr="Secrets were required") if "up" in command else Result()

        result = test_wifi(credentials, runner=auth_runner, candidate_path=candidate,
                           monotonic=lambda: 1.0)
        self.assertEqual(result.code, "authentication")
        self.assertNotIn(credentials.psk, result.message)

        def timeout_runner(command, **kwargs):
            if "up" in command:
                raise subprocess.TimeoutExpired(command, kwargs["timeout"])
            return Result()

        result = test_wifi(credentials, runner=timeout_runner, candidate_path=candidate,
                           monotonic=lambda: 1.0)
        self.assertEqual(result.code, "timeout")
        self.assertFalse(candidate.exists())

    def test_local_http_test_does_not_save_and_confirmation_rules_apply(self):
        original = self.config.read_bytes()
        updates, actions = [], []

        def tester(credentials):
            return WifiTestResult(True, "success", "Wi-Fi connection successful. Connected to: " + credentials.ssid_text)

        def updater(credentials, path):
            updates.append(credentials)
            update_wifi_config(credentials, path, sync=lambda: None)

        state = SetupState(self.config, tester=tester, updater=updater,
                           cleanup=lambda: None, system_action=actions.append)
        server = SetupServer(state)
        self.assertEqual(server.server_address[0], SETUP_HOST)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        try:
            def post(fields):
                body = urlencode({"csrf": state.csrf, **fields})
                connection = http.client.HTTPConnection(SETUP_HOST, SETUP_PORT, timeout=3)
                connection.request("POST", "/action", body,
                                   {"Host": f"{SETUP_HOST}:{SETUP_PORT}",
                                    "Content-Type": "application/x-www-form-urlencoded"})
                response = connection.getresponse()
                data = response.read().decode()
                connection.close()
                return response.status, data

            status, page = post({"action": "test", "ssid": "NetworkA", "password": "Example123"})
            self.assertEqual(status, 200)
            self.assertIn("TESTED SUCCESSFULLY", page)
            self.assertEqual(self.config.read_bytes(), original)
            self.assertFalse(updates)

            status, page = post({"action": "save", "ssid": "NetworkA", "password": ""})
            self.assertEqual(status, 200)
            self.assertEqual(len(updates), 1)
            self.assertNotIn("Settings not tested", page)

            before_untested = self.config.read_bytes()
            status, page = post({"action": "save", "ssid": "OtherNetwork", "password": "OtherPass123"})
            self.assertEqual(status, 200)
            self.assertIn("Settings not tested", page)
            self.assertEqual(self.config.read_bytes(), before_untested)
            pending = re.search(r'name=pending value="([^"]+)"', page).group(1)
            status, _page = post({"action": "confirm-save", "pending": pending})
            self.assertEqual(status, 200)
            self.assertEqual(updates[-1].ssid_text, "OtherNetwork")

            saved_before_shutdown = self.config.read_bytes()
            status, _page = post({"action": "shutdown"})
            self.assertEqual(status, 200)
            self.assertEqual(actions, ["poweroff"])
            self.assertEqual(self.config.read_bytes(), saved_before_shutdown)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_setup_profile_is_ephemeral_and_online_profile_untouched(self):
        launcher = (PROJECT / "rootfs-overlay/usr/local/libexec/4tw-wifi-setup-browser").read_text()
        self.assertIn('runtime / "4tw-wifi-setup-profile"', launcher)
        self.assertIn("shutil.rmtree(profile", launcher)
        self.assertNotIn("/home/kiosk/.mozilla/4tw", launcher)
        self.assertIn('"browser.formfill.enable", false', launcher)


if __name__ == "__main__":
    unittest.main(verbosity=2)
