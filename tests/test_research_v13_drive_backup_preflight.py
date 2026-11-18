"""Offline Drive-preflight regression, no Google/FinMind HTTP calls."""
from types import SimpleNamespace
import pytest
from research_backtest import v13_drive_backup_preflight as p

def env():
    return {
        "TW_VOLUME_GDRIVE_CLIENT_ID": "dummy-client",
        "TW_VOLUME_GDRIVE_CLIENT_SECRET": "private-sensitive-placeholder",
        "TW_VOLUME_GDRIVE_REFRESH_TOKEN": "private-sensitive-refresh-token",
        "TW_VOLUME_GDRIVE_FOLDER_ID": "validFolder12345",
    }

class MockFiles:
    def list(self, *, q, fields, pageSize):
        assert q == "'validFolder12345' in parents and trashed = false"
        assert pageSize == 1
        return SimpleNamespace(execute=lambda: {"files": []})

class MockDrive:
    def files(self):
        return MockFiles()

def test_successful_probe_without_provider_requests_or_archive_claim():
    r = p.probe(env(), client_factory=lambda _: MockDrive())
    assert r["safe_to_start_source_download"]
    assert not r["permanent_archive_completed"]
    assert r["no_finmind_requests"]

def test_missing_secret_fails_before_client():
    v = env()
    v["TW_VOLUME_GDRIVE_REFRESH_TOKEN"] = ""
    with pytest.raises(RuntimeError, match="DRIVE_OAUTH_SECRETS_OR_FOLDER_MISSING"):
        p.probe(v, client_factory=lambda _: (_ for _ in ()).throw(AssertionError("called")))

def test_invalid_grant_is_classified_without_secret_leak():
    secret = env()["TW_VOLUME_GDRIVE_REFRESH_TOKEN"]
    class BadDrive:
        def files(self):
            class Q:
                def list(self, **kwargs):
                    def execute():
                        raise RuntimeError("invalid_grant: Token expired or revoked " + secret)
                    return SimpleNamespace(execute=execute)
            return Q()
    with pytest.raises(RuntimeError, match="DRIVE_OAUTH_REAUTHORIZATION_REQUIRED") as e:
        p.probe(env(), client_factory=lambda _: BadDrive())
    assert secret not in str(e.value)
    assert e.value.__cause__ is None

def test_other_failure_and_invalid_folder_fail_closed():
    assert p.classify_probe_failure(RuntimeError("503 timeout secret")) == "DRIVE_PREFLIGHT_ERROR_REVIEW_REQUIRED"
    assert p.classify_probe_failure(RuntimeError("insufficientPermissions")) == "DRIVE_FOLDER_PERMISSION_REVIEW_REQUIRED"
    with pytest.raises(RuntimeError, match="DRIVE_FOLDER_ID_INVALID"):
        p.validate_environment(dict(env(), TW_VOLUME_GDRIVE_FOLDER_ID="invalid!"))
