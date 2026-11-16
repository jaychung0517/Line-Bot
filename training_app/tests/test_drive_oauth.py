"""No-network OAuth safety checks; no Google credentials are required."""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from drive_source import READONLY_SCOPE, fetch_pilot_zip, oauth_user_credentials

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "authorize_drive_oauth.py"


class DriveOAuthTests(unittest.TestCase):
    def test_scope_readonly_and_no_write_authorization(self):
        self.assertEqual(READONLY_SCOPE, ["https://www.googleapis.com/auth/drive.readonly"])

    def test_partial_and_blank_credentials_rejected(self):
        for details in [None, {}, {"client_id": "x"},
                        {"client_id": "x", "client_secret": "y", "refresh_token": ""}]:
            with self.subTest(details=str(details)):
                with self.assertRaises(ValueError):
                    oauth_user_credentials(details)

    def test_safe_credential_constructor_without_google_network(self):
        fake_google = types.ModuleType("google")
        fake_google.__path__ = []
        fake_oauth = types.ModuleType("google.oauth2")
        fake_oauth.__path__ = []
        fake_credentials = types.ModuleType("google.oauth2.credentials")

        class FakeCredentials:
            def __init__(self, **kwargs):
                self.kwargs = kwargs
        fake_credentials.Credentials = FakeCredentials

        with patch.dict(sys.modules, {
            "google": fake_google,
            "google.oauth2": fake_oauth,
            "google.oauth2.credentials": fake_credentials,
        }):
            creds = oauth_user_credentials({
                "client_id": "id", "client_secret": "secret", "refresh_token": "refresh"
            })
        self.assertEqual(creds.kwargs["token"], None)
        self.assertEqual(creds.kwargs["scopes"], READONLY_SCOPE)
        self.assertEqual(creds.kwargs["token_uri"], "https://oauth2.googleapis.com/token")

    def test_invalid_folder_rejected_before_credential_use(self):
        with self.assertRaisesRegex(ValueError, "資料夾"):
            fetch_pilot_zip("../unsafe", oauth_user={})

    def test_private_token_file_never_overwritten_without_explicit_flag(self):
        spec = importlib.util.spec_from_file_location("authorize_drive_oauth", SCRIPT_PATH)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "token.json"
            mod.save_private_json(output, {"refresh_token": "first"})
            with self.assertRaises(FileExistsError):
                mod.save_private_json(output, {"refresh_token": "second"})
            self.assertEqual(json.loads(output.read_text())["refresh_token"], "first")


if __name__ == "__main__":
    unittest.main()
