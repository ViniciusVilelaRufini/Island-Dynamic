"""Installer steps with fake Windows calls: nothing here touches LSA, services or ProgramData."""
import pytest
import pywintypes

from conftest import make_store, unit_vec
from face_hello import config
from face_hello.store import FaceStore
from faceid import setup


@pytest.fixture
def stored(monkeypatch):
    saved = {}
    monkeypatch.setattr(setup.cred_vault, "store_password", saved.__setitem__)
    return saved


def typed(monkeypatch, *answers):
    left = list(answers)
    monkeypatch.setattr(setup.getpass, "getpass", lambda _: left.pop(0))


def windows(monkeypatch, right, code=1326):
    def check(user, password):
        if password != right:
            raise pywintypes.error(code, "LogonUser", "refused")
    monkeypatch.setattr(setup, "check_password", check)


def test_password_is_stored_only_after_windows_accepts_it(monkeypatch, stored, capsys):
    typed(monkeypatch, "wrong", "right")
    windows(monkeypatch, "right")
    setup.ask_password("me")
    assert stored == {"me": "right"}
    out = capsys.readouterr().out
    assert "wrong" not in out and "right" not in out


@pytest.mark.parametrize("answers,code", [(["a", "b", "c"], 1326), (["a"], 1909), ([""], 1326)])
def test_rejected_password_is_never_stored(monkeypatch, stored, answers, code):
    typed(monkeypatch, *answers)
    windows(monkeypatch, "right", code)
    with pytest.raises(setup.SetupError):
        setup.ask_password("me")
    assert not stored


def test_import_writes_face_and_lock_screen_preferences(tmp_path, monkeypatch):
    source = make_store(tmp_path)
    source.add_profile("demo", unit_vec(1))
    source.add_profile("demo", unit_vec(1, 0.1), replace=False)
    source.save()
    lang, mode = tmp_path / "lang.txt", tmp_path / "mode.txt"
    monkeypatch.setattr(config, "AVATAR_DIR", tmp_path / "avatars")
    monkeypatch.setattr(config, "LANG_FILE", lang)
    monkeypatch.setattr(config, "UNLOCK_START_MODE_FILE", mode)
    target = tmp_path / "installed.dat"
    assert setup.import_face("pessoa", source.path, target) == 2
    result = FaceStore(target).load()
    assert {p.name for p in result.list_profiles()} == {"pessoa"}
    assert result.get_settings()["language"] == "pt"
    assert lang.read_text() == "pt" and mode.read_text() == "signin"


def test_refuses_to_run_outside_the_installed_folder(monkeypatch):
    monkeypatch.setattr(config, "IS_INSTALLED", False)
    assert setup.main(["password"]) == 1


def test_reason_file_has_the_code_but_not_the_password(tmp_path, monkeypatch, stored):
    reason = tmp_path / "motivo.txt"
    monkeypatch.setenv("FACEID_MOTIVO", str(reason))
    monkeypatch.setattr(config, "IS_INSTALLED", True)
    monkeypatch.setattr(setup, "account", lambda: "me")
    typed(monkeypatch, "segredo1", "segredo2", "segredo3")
    windows(monkeypatch, "right")
    assert setup.main(["password"]) == 1
    text = reason.read_text(encoding="utf-8-sig")
    assert "1326" in text and "segredo" not in text


@pytest.mark.parametrize("answers,expected", [
    ([0], "SENHA CERTA: o instalador"),
    ([1326, 0, 0], "atualizou"),
    ([1326, 0, 1326], "este PC não a reconhece"),
    ([1326, 1326], "RECUSADA"),
])
def test_trying_the_password_stores_nothing(monkeypatch, stored, answers, expected):
    left = list(answers)

    def check(user, password, domain=None):
        code = left.pop(0)
        if code:
            raise pywintypes.error(code, "LogonUser", "refused")
    monkeypatch.setattr(setup, "check_password", check)
    monkeypatch.setattr(setup, "microsoft_account", lambda: "a@example.com")
    typed(monkeypatch, "segredo")
    result = setup.try_password("me")
    assert expected in result and "segredo" not in result and not left and not stored
