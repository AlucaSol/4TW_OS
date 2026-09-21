#!/usr/bin/python3
import base64
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "rootfs-overlay/usr/local/lib/4tw"))
from appliance import NETWORK_TEST_UUID
from wifi_setup import (SetupState, WifiTestResult, read_saved_credentials,
                        run_console, test_wifi, update_wifi_config,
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

    def test_ascii_unicode_and_empty_or_invalid_input(self):
        self.assertEqual(validate_credentials("HomeNetwork", "Example123").ssid, b"HomeNetwork")
        self.assertEqual(validate_credentials("Café", "pässword1").ssid, "Café".encode())
        for ssid, password in (("", "password1"), ("x" * 33, "password1"),
                               ("Network", ""), ("Network", "short"),
                               ("bad\nname", "password1")):
            with self.assertRaises(ValueError):
                validate_credentials(ssid, password)

    def test_success_uses_root_runtime_keyfile_then_removes_plaintext_file(self):
        commands, loaded = [], []
        candidate = self.root / "candidate.nmconnection"
        credentials = validate_credentials("NetworkA", "Example123")

        def runner(command, **_kwargs):
            commands.append(command)
            if "load" in command:
                loaded.append((candidate.stat().st_mode & 0o777, candidate.read_text()))
            return Result()

        result = test_wifi(credentials, runner=runner, candidate_path=candidate,
                           monotonic=lambda: 1.0)
        self.assertTrue(result.success)
        self.assertFalse(candidate.exists())
        self.assertEqual(loaded[0][0], 0o600)
        self.assertIn("psk=Example123", loaded[0][1])
        self.assertIn("hidden=true", loaded[0][1])
        flattened = "\n".join(" ".join(command) for command in commands)
        self.assertNotIn("Example123", flattened)
        self.assertIn(NETWORK_TEST_UUID, flattened)
        self.assertNotIn("Example123", result.message)

    def test_failures_timeout_and_repeated_attempt_cleanup(self):
        credentials = validate_credentials("MissingNetwork", "Example123")
        candidate = self.root / "candidate.nmconnection"
        commands = []

        def missing_runner(command, **_kwargs):
            commands.append(command)
            if "up" in command:
                return Result(10, stderr="No network with SSID was found")
            return Result()

        for _attempt in range(2):
            result = test_wifi(credentials, runner=missing_runner, candidate_path=candidate,
                               monotonic=lambda: 1.0)
            self.assertEqual(result.code, "not-found")
            self.assertFalse(candidate.exists())
        self.assertGreaterEqual(sum("delete" in command for command in commands), 4)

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

    def test_test_does_not_save_and_edit_invalidates_success(self):
        original = self.config.read_bytes()
        state = SetupState(
            self.config,
            tester=lambda credentials: WifiTestResult(True, "success", "Connected: " + credentials.ssid_text),
            updater=lambda credentials, path: update_wifi_config(credentials, path, sync=lambda: None),
            cleanup=lambda: None)
        state.set_candidate("NetworkA", "Example123")
        self.assertTrue(state.test_current().success)
        self.assertTrue(state.is_tested())
        self.assertEqual(self.config.read_bytes(), original)
        state.set_candidate("NetworkA", "Changed123")
        self.assertFalse(state.is_tested())

    def test_console_test_save_and_same_boot_online_handoff(self):
        outputs, transitions, cleanups = [], [], []
        responses = iter(("NetworkA", "t", "o"))
        passwords = iter(("Example123",))
        state = SetupState(
            self.config,
            tester=lambda credentials: WifiTestResult(True, "success", "Wi-Fi connection successful."),
            updater=lambda credentials, path: update_wifi_config(credentials, path, sync=lambda: None),
            cleanup=lambda: cleanups.append(True))
        run_console(
            state=state, input_fn=lambda _prompt: next(responses),
            password_fn=lambda _prompt: next(passwords), emit=outputs.append,
            online_fn=lambda: transitions.append("online") or True,
            offline_fn=lambda: transitions.append("offline") or True,
            poweroff_fn=lambda: transitions.append("poweroff") or True)
        saved = read_saved_credentials(self.config)
        self.assertEqual((saved.ssid_text, saved.psk), ("NetworkA", "Example123"))
        self.assertEqual(transitions, ["online"])
        self.assertGreaterEqual(len(cleanups), 2)
        self.assertNotIn("Example123", "\n".join(outputs))

    def test_untested_save_confirmation_and_poweroff_without_extra_save(self):
        outputs, actions, updates = [], [], []
        responses = iter(("RemoteNetwork", "s", "n", "s", "y", "p"))
        state = SetupState(
            self.config, tester=lambda _credentials: WifiTestResult(False, "failed", "Unable"),
            updater=lambda credentials, path: (updates.append(credentials),
                                               update_wifi_config(credentials, path, sync=lambda: None)),
            cleanup=lambda: None)
        run_console(
            state=state, input_fn=lambda _prompt: next(responses),
            password_fn=lambda _prompt: "RemotePass123", emit=outputs.append,
            online_fn=lambda: actions.append("online") or True,
            offline_fn=lambda: actions.append("offline") or True,
            poweroff_fn=lambda: actions.append("poweroff") or True)
        self.assertEqual(len(updates), 1)
        self.assertEqual(actions, ["poweroff"])
        self.assertIn("not been successfully tested", "\n".join(outputs))

    def test_existing_ssid_default_and_password_are_never_displayed(self):
        saved = validate_credentials("SavedNetwork", "SecretPassword")
        update_wifi_config(saved, self.config, sync=lambda: None)
        outputs, prompts, actions = [], [], []
        responses = iter(("", "p"))

        def password(prompt):
            prompts.append(prompt)
            return ""

        state = SetupState(self.config, cleanup=lambda: None)
        run_console(state=state, input_fn=lambda _prompt: next(responses), password_fn=password,
                    emit=outputs.append, online_fn=lambda: True, offline_fn=lambda: True,
                    poweroff_fn=lambda: actions.append("poweroff") or True)
        display = "\n".join(outputs + prompts)
        self.assertIn("SavedNetwork", display)
        self.assertNotIn("SecretPassword", display)
        self.assertEqual(state.candidate.psk, "SecretPassword")
        self.assertEqual(actions, ["poweroff"])

    def test_cancel_offers_fixed_offline_path_without_shell(self):
        outputs, actions = [], []
        responses = iter((None, "f"))

        def input_value(_prompt):
            value = next(responses)
            if value is None:
                raise EOFError
            return value

        state = SetupState(self.config, cleanup=lambda: None)
        run_console(state=state, input_fn=input_value, password_fn=lambda _prompt: "unused",
                    emit=outputs.append, online_fn=lambda: actions.append("online") or True,
                    offline_fn=lambda: actions.append("offline") or True,
                    poweroff_fn=lambda: actions.append("poweroff") or True)
        self.assertEqual(actions, ["offline"])
        source = (PROJECT / "rootfs-overlay/usr/local/lib/4tw/wifi_setup.py").read_text()
        self.assertNotIn("shell=True", source)
        self.assertNotIn("/bin/sh", source)


if __name__ == "__main__":
    unittest.main(verbosity=2)
