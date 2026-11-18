"""Offline safety tests for preserving an existing Drive backup folder during OAuth renewal."""
import subprocess
import sys
import pytest
from research_backtest import drive_oauth_setup as m


def test_existing_app_folder_id_accepted_without_url_conversion():
    assert m.validate_existing_folder_id("1MfPoWRlPz3ltXCHcl1WoE_nBYOKtUWRp") == (
        "1MfPoWRlPz3ltXCHcl1WoE_nBYOKtUWRp"
    )


@pytest.mark.parametrize("bad", [
    "https://drive.google.com/drive/folders/abc123xyz123",
    "../secrets", "a/b", " ", "short", "a" * 201, None,
])
def test_invalid_folder_id_fails_closed_without_google_calls(bad):
    with pytest.raises(ValueError, match="Invalid existing Drive folder ID"):
        m.validate_existing_folder_id(bad)


def test_local_cli_help_documents_reuse_flag_without_google_calls():
    result = subprocess.run(
        [sys.executable, "-m", "research_backtest.drive_oauth_setup", "--help"],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0
    assert "--existing-folder-id" in result.stdout
    assert "--configure-github" in result.stdout
