import json
import os

import pytest

from screentochatgpt import config


def make(tmp_path, legacy=()):
    return config.Store(str(tmp_path / "s.json"), legacy=list(legacy))


def test_first_run_has_prompts_and_text(tmp_path):
    cfg = make(tmp_path).all()
    assert [p["name"] for p in cfg["prompts"]] == [n for n, _ in config.BUILTIN_PROMPTS]
    assert cfg["prompt_text"] == cfg["prompts"][0]["text"]


def test_version_1_prompts_and_switches_are_imported(tmp_path):
    old = tmp_path / "old.json"
    # version 1 files can start with a byte-order mark
    old.write_text(json.dumps({"custom_presets": {"XAUUSD": "gold ✓"}, "auto_send": True,
                               "last_prompt": "hello"}), encoding="utf-8-sig")
    cfg = make(tmp_path, [str(old), str(tmp_path / "missing.json")]).all()
    assert cfg["prompts"][-1]["name"] == "XAUUSD" and cfg["prompts"][-1]["text"] == "gold ✓"
    assert cfg["auto_send"] is True and cfg["prompt_text"] == "hello"


def test_broken_old_file_is_ignored(tmp_path):
    old = tmp_path / "old.json"
    old.write_text("{nope")
    assert make(tmp_path, [str(old)]).all()["prompts"]


def test_changes_survive_a_restart(tmp_path):
    make(tmp_path).update(new_chat=True, prompt_text="සිංහල")
    again = make(tmp_path).all()
    assert again["new_chat"] is True and again["prompt_text"] == "සිංහල"


def test_unreadable_settings_are_kept_and_reported(tmp_path):
    path = tmp_path / "s.json"
    path.write_text("{ my prompts", encoding="utf-8")
    store = make(tmp_path)
    assert store.notice and (tmp_path / "s.json.broken").read_text() == "{ my prompts"
    assert store.all()["prompts"]


def test_wrong_types_fall_back_to_defaults(tmp_path):
    (tmp_path / "s.json").write_text(json.dumps(
        {"hotkey": 5, "prompts": [{"name": "a"}, {"name": "b", "text": "c"}], "junk": 1}))
    cfg = make(tmp_path).all()
    assert cfg["hotkey"] == "Ctrl+Alt+G" and [p["name"] for p in cfg["prompts"]] == ["b"]
    assert "junk" not in cfg


def test_unknown_setting_is_refused(tmp_path):
    with pytest.raises(KeyError):
        make(tmp_path).update(nope=1)


def test_api_key_is_encrypted_on_disk():
    config.save_api_key("sk-test-123")
    with open(os.path.join(config.data_dir(), "openai.key"), "rb") as f:
        assert b"sk-test-123" not in f.read()
    assert config.load_api_key() == "sk-test-123"
    config.save_api_key("")
    assert config.load_api_key() == ""
