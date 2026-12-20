import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.settings import SETTINGS_ENV_VAR, Settings, load_settings

DEFAULT_FILE = Path(__file__).resolve().parent.parent / "settings" / "default.json"


def test_defaults_file_matches_code():
    assert json.loads(DEFAULT_FILE.read_text()) == Settings().model_dump()


def test_cap_must_not_be_below_target():
    with pytest.raises(ValidationError):
        Settings(chunk_target_tokens=500, chunk_cap_tokens=400)


def test_overlap_must_be_smaller_than_target():
    with pytest.raises(ValidationError):
        Settings(chunk_target_tokens=100, chunk_cap_tokens=120, chunk_overlap_tokens=100)


def test_load_from_path_overrides_defaults(tmp_path):
    f = tmp_path / "s.json"
    f.write_text(json.dumps({"chunk_target_tokens": 250, "chunk_cap_tokens": 300}))
    s = load_settings(f)
    assert s.chunk_target_tokens == 250 and s.chunk_overlap_tokens == 60


def test_load_from_env_var(tmp_path, monkeypatch):
    f = tmp_path / "s.json"
    f.write_text(json.dumps({"ocr_min_chars": 5}))
    monkeypatch.setenv(SETTINGS_ENV_VAR, str(f))
    assert load_settings().ocr_min_chars == 5


def test_load_without_path_or_env_gives_defaults(monkeypatch):
    monkeypatch.delenv(SETTINGS_ENV_VAR, raising=False)
    assert load_settings() == Settings()
