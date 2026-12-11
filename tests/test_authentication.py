import os
import tempfile
import unittest
from unittest.mock import patch

import app as app_module


class AuthenticationTests(unittest.TestCase):
    def setUp(self):
        self.original_pin = app_module.LOGIN_PIN
        self.original_db = app_module.AUTH_ATTEMPTS_DB
        self.original_testing = app_module.app.config["TESTING"]
        self.temp_dir = tempfile.TemporaryDirectory()
        app_module.LOGIN_PIN = "123456"
        app_module.AUTH_ATTEMPTS_DB = os.path.join(self.temp_dir.name, "attempts.sqlite3")
        app_module.init_login_attempt_store()
        app_module.app.config["TESTING"] = True
        self.client = app_module.app.test_client()
        self.email_patch = patch.object(app_module, "send_notification_email")
        self.email_patch.start()

    def tearDown(self):
        self.email_patch.stop()
        app_module.LOGIN_PIN = self.original_pin
        app_module.AUTH_ATTEMPTS_DB = self.original_db
        app_module.app.config["TESTING"] = self.original_testing
        self.temp_dir.cleanup()

    def test_pin_is_the_default_login_method(self):
        response = self.client.get("/")

        self.assertIn(b'value="pin"', response.data)
        self.assertIn(b"Use backup code", response.data)

    def test_correct_pin_authenticates(self):
        response = self.client.post(
            "/verify_code",
            data={"login_method": "pin", "code": "123456"}
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"login-success-panel", response.data)
        self.assertIn(b'heart-unlock-stage is-unlocking" role="img"', response.data)
        self.assertIn(b'class="key-object"', response.data)
        self.assertIn(b'id="popup-overlay" class="hidden"', response.data)
        with self.client.session_transaction() as session:
            self.assertTrue(session["authenticated"])

    def test_pin_must_be_exactly_six_digits(self):
        response = self.client.post(
            "/verify_code",
            data={"login_method": "pin", "code": "1234567"}
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Incorrect PIN.", response.data)
        with self.client.session_transaction() as session:
            self.assertNotIn("authenticated", session)

    def test_backup_code_remains_available(self):
        response = self.client.post(
            "/verify_code",
            data={"login_method": "backup", "code": "Shan26S"}
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"login-success-panel", response.data)

    def test_backup_code_works_when_pin_is_not_configured(self):
        app_module.LOGIN_PIN = ""
        response = self.client.post(
            "/verify_code",
            data={"login_method": "pin", "code": "123456"}
        )

        self.assertEqual(response.status_code, 503)
        self.assertIn(b"PIN login is not configured", response.data)

        response = self.client.post(
            "/verify_code",
            data={"login_method": "backup", "code": "Shan26S"}
        )
        self.assertEqual(response.status_code, 200)

    def test_repeated_failures_lock_out_both_login_methods(self):
        for _ in range(app_module.MAX_LOGIN_ATTEMPTS):
            response = self.client.post(
                "/verify_code",
                data={"login_method": "pin", "code": "000000"}
            )

        self.assertEqual(response.status_code, 429)
        self.assertIn("Retry-After", response.headers)

        response = self.client.post(
            "/verify_code",
            data={"login_method": "backup", "code": "Shan26S"}
        )
        self.assertEqual(response.status_code, 429)


if __name__ == "__main__":
    unittest.main()
