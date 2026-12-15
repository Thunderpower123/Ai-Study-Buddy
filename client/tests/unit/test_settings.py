"""F12: a missing or blank key stops startup and names the key, without leaking values."""
import os
import subprocess
import sys

import pytest
from conftest import CLIENT_DIR, DUMMY_ENV


def _import_settings(tmp_path, env):
    base = {k: v for k, v in os.environ.items() if k not in DUMMY_ENV}
    return subprocess.run(
        [sys.executable, "-c", "import config.settings"],
        cwd=tmp_path,
        env={**base, "PYTHONPATH": CLIENT_DIR, "ENV_FILE": "", **env},
        capture_output=True,
        text=True,
    )


@pytest.mark.parametrize("key", sorted(DUMMY_ENV))
@pytest.mark.parametrize("value", [None, "", "   "])
def test_missing_or_blank_key_stops_startup(tmp_path, key, value):
    env = dict(DUMMY_ENV)
    if value is None:
        del env[key]
    else:
        env[key] = value
    result = _import_settings(tmp_path, env)
    assert result.returncode != 0
    assert f"Missing or blank required settings: {key}" in result.stderr
    assert not any(v in result.stderr for v in env.values() if v.strip())


def test_all_keys_present_starts(tmp_path):
    assert _import_settings(tmp_path, DUMMY_ENV).returncode == 0
