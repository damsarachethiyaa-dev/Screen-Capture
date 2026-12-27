import os
import time

import pytest

import fake_openai
from screentochatgpt import app, area, config, keys, openai_client, screens, target


# -- shortcuts --------------------------------------------------------------
@pytest.mark.parametrize("text, expected", [
    ("Ctrl+Alt+G", (3, ord("G"))), ("Ctrl+Shift+5", (6, ord("5"))),
    ("F9", (0, 0x78)), ("Alt+F1", (1, 0x70)), ("Win+Shift+S", (12, ord("S")))])
def test_hotkeys_parse(text, expected):
    assert keys.parse_hotkey(text) == expected


@pytest.mark.parametrize("text", ["", "G", "Shift+G", "Ctrl+", "Ctrl+Nope", "Foo+G", "Ctrl+é"])
def test_bad_hotkeys_are_refused(text):
    with pytest.raises(ValueError):
        keys.parse_hotkey(text)


# -- ChatGPT windows ----------------------------------------------------------
def test_auto_send_never_happens_in_codex_mode():
    new, classic = target.APPS["chatgpt"], target.APPS["classic"]
    assert not target.may_auto_send(new, ["Switch mode, current mode: Codex", "Send"])
    assert not target.may_auto_send(new, ["Send"])          # mode unknown: stay careful
    assert target.may_auto_send(new, ["Switch mode, current mode: Chat"])
    assert target.may_auto_send(classic, ["Send"])


def test_upload_state_is_read_from_button_names():
    wanted = ["screen1-a", "screen2-a"]
    early = ["Remove screen1-a.png", "Remove screen2-a.png", "Send"]
    done = ["screen1-a.webp", "Remove screen1-a.webp", "screen2-a.webp", "Remove screen2-a.webp"]
    assert target.attached(early, wanted) == 2 and not target.uploaded(early, wanted)
    assert target.uploaded(done, wanted)


# -- pictures -------------------------------------------------------------------
def test_area_corners_can_come_in_any_order():
    assert area.normalise((50, 60), (10, 20), (100, 100)) == (10, 20, 50, 60)
    assert area.normalise((-5, 0), (500, 40), (100, 100)) == (0, 0, 100, 40)


def test_only_old_captures_are_removed():
    folder = config.captures_dir()
    for name, age in (("old.png", 90000), ("new.png", 60), ("note.txt", 90000)):
        path = os.path.join(folder, name)
        open(path, "w").close()
        os.utime(path, (time.time() - age,) * 2)
    screens.purge_old_captures()
    assert sorted(os.listdir(folder)) == ["new.png", "note.txt"]


# -- answers ----------------------------------------------------------------------
@pytest.fixture
def server(monkeypatch):
    srv = fake_openai.start()
    monkeypatch.setenv("STC_OPENAI_BASE", f"http://127.0.0.1:{srv.server_port}/v1")
    yield srv
    srv.shutdown()


def test_only_chat_models_are_listed(server):
    assert openai_client.list_models("good") == ["gpt-6.1-terra", "gpt-6-luna"]


@pytest.mark.parametrize("key, words", [("bad", "didn't accept"), ("broke", "no credit")])
def test_key_problems_are_explained(server, key, words):
    with pytest.raises(openai_client.ApiError, match=words):
        openai_client.list_models(key)


def test_no_connection_is_explained(monkeypatch):
    monkeypatch.setenv("STC_OPENAI_BASE", "http://127.0.0.1:9/v1")
    with pytest.raises(openai_client.ApiError, match="internet"):
        openai_client.list_models("good")


@pytest.mark.parametrize("text, words", [("drop", "closed before"), ("fail", "gave up")])
def test_interrupted_answers_raise(server, text, words):
    with pytest.raises(openai_client.ApiError, match=words):
        list(openai_client.stream("good", "m", [openai_client.user_message(text)]))


@pytest.fixture
def engine(server, monkeypatch, tmp_path):
    monkeypatch.setattr(target, "installed", lambda: set())
    config.save_api_key("good")
    seen = []
    eng = app.Engine(config.Store(str(tmp_path / "s.json"), legacy=[]), seen.append)
    eng.seen = seen
    return eng


def picture(tmp_path):
    path = tmp_path / "a.png"
    path.write_bytes(b"\x89PNG fake")
    return str(path)


def test_without_chatgpt_installed_answers_come_here(engine):
    assert engine.store.get("target") == "api"


def test_answer_then_follow_up_keeps_the_conversation(engine, tmp_path):
    engine._guarded(lambda: engine._deliver([picture(tmp_path)]))
    engine.follow_up("and now?")
    first, second = fake_openai.Handler.requests
    assert first["store"] is False and first["input"][0]["content"][1]["type"] == "input_image"
    assert [m["role"] for m in second["input"]] == ["user", "assistant", "user"]
    text = "".join(e["piece"] for e in engine.seen if e["type"] == "answer")
    assert text == fake_openai.ANSWER * 2


def test_failed_question_reports_and_frees_the_app(engine):
    config.save_api_key("bad")
    engine._guarded(lambda: engine._ask("hi"))
    assert engine.chat == [] and not engine.busy.locked()
    assert engine.seen[-1] == {"type": "busy", "on": False}
    assert any(e.get("kind") == "error" for e in engine.seen)


def test_missing_key_opens_settings(engine):
    config.save_api_key("")
    engine._guarded(lambda: engine._ask("hi"))
    assert {"type": "need_key"} in engine.seen


def test_everything_skipped_is_explained(engine, monkeypatch):
    monkeypatch.setattr(screens, "list_screens", lambda: [{"id": "a"}])
    engine.store.update(skipped_screens=["a"])
    engine.capture_screens()
    assert any("Every screen is skipped" in str(e.get("text")) for e in engine.seen)


def test_page_can_only_change_known_settings(engine):
    class Fake:
        store = engine.store
    bridge = app.Bridge(Fake)
    bridge.set("new_chat", True)
    for name, value in (("hotkey", "F1"), ("new_chat", "yes"), ("window", {})):
        with pytest.raises(ValueError):
            bridge.set(name, value)
