"""Castilian Spanish WoW layer: party, guild, reply, and invite intents.

Covers the intent phrases in defaults/channel_languages.json, the WoW Castellano
preset, forced Spanish transcription, Spanish spoken punctuation, and the exact
chat text generated for accented and ñ-containing samples.
"""

import json
import os
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from wow_voice_chat import (
    WoWVoiceChat,
    _invite_target,
    _replace_spanish_spoken_punctuation,
)


PRESETS_FILE = Path(__file__).parents[1] / "defaults" / "game_presets.json"
REAL_EXISTS = os.path.exists
PASTED_TEXT = []


@pytest.fixture(scope="module")
def castellano():
    with open(PRESETS_FILE, encoding="utf-8") as source:
        return json.load(source)["wow_castellano"]


@pytest.fixture(scope="module")
def wow_forever():
    with open(PRESETS_FILE, encoding="utf-8") as source:
        return json.load(source)["wow_forever"]


@contextmanager
def _capture_clipboard(text, _plugin_dir):
    PASTED_TEXT.append(text)
    yield {}


def _mock_path_exists(path):
    if "ydotool" in str(path):
        return True
    return REAL_EXISTS(path)


@pytest.fixture(autouse=True)
def clipboard_and_ydotool(monkeypatch):
    PASTED_TEXT.clear()
    monkeypatch.setattr("wow_voice_chat.temporary_clipboard", _capture_clipboard)
    monkeypatch.setattr(os.path, "exists", _mock_path_exists)


def make_service(preset, **kwargs):
    kwargs.setdefault("transcription_language", "es")
    return WoWVoiceChat(preset=preset, lazy_load=True, **kwargs)


# ---------------------------------------------------------------------------
# Preset file
# ---------------------------------------------------------------------------

class TestCastellanoPreset:
    def test_forces_spanish_transcription_and_trigger_language(self, castellano):
        assert castellano["transcription_language"] == "es"
        assert castellano["channel_trigger_language"] == "es"

    def test_keeps_wow_forever_channels_and_enter_keys(self, castellano, wow_forever):
        for channel, command in wow_forever["channels"].items():
            assert castellano["channels"][channel] == command
        assert castellano["chat_open_key"] == "enter"
        assert castellano["chat_send_key"] == "enter"

    def test_adds_invite_command_and_targets_existing_default(self, castellano):
        assert castellano["channels"]["invite"] == "/invite "
        assert castellano["default_channel"] in castellano["channels"]


# ---------------------------------------------------------------------------
# Intent parsing
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("spoken, channel, message", [
    ("grupo vamos al jefe", "party", "vamos al jefe"),
    ("Chat de grupo, ¿listos?", "party", "¿listos?"),
    ("hermandad, ¿alguien conectado?", "guild", "¿alguien conectado?"),
    ("Hermandad vamos a por la mazmorra", "guild", "vamos a por la mazmorra"),
    ("chat de hermandad: ¡buen trabajo!", "guild", "¡buen trabajo!"),
    ("responder sí, vamos", "reply", "sí, vamos"),
    ("Responde al susurro: mañana sí", "reply", "mañana sí"),
    ("responde ahora", "reply", "ahora"),
    ("decir hola a todos", "say", "hola a todos"),
])
def test_spanish_intents_choose_the_channel(castellano, spoken, channel, message):
    service = make_service(castellano)
    assert service.parse_channel_and_text(spoken) == (channel, message)


@pytest.mark.parametrize("spoken, target", [
    ("invitar a Juan", "Juan"),
    ("invita a Maria", "Maria"),
    ("Invitar a Iñigo", "Iñigo"),
    ("invitar a Muñoz.", "Muñoz"),
    ("invitar a juan por favor", "Juan"),
    ("Invitar a: pedro", "Pedro"),
    ("invitar Álvaro", "Álvaro"),
])
def test_invite_phrases_extract_one_name(castellano, spoken, target):
    service = make_service(castellano)
    assert service.parse_channel_and_text(spoken) == ("invite", target)


def test_invite_without_a_name_yields_empty_target(castellano):
    service = make_service(castellano)
    assert service.parse_channel_and_text("invitar a") == ("invite", "")


def test_invite_target_title_cases_and_drops_noise():
    assert _invite_target("juan") == "Juan"
    assert _invite_target("JUAN") == "Juan"
    assert _invite_target("  ...pedro, ") == "Pedro"
    assert _invite_target("123 ") == ""
    assert _invite_target("") == ""
    # A trailing preposition is not a name when the utterance ends after "a".
    assert _invite_target("a") == ""
    assert _invite_target("a Juan") == "Juan"


def test_plain_spanish_sentence_goes_to_default_channel(castellano):
    service = make_service(castellano)
    assert service.parse_channel_and_text("¿Qué tal, mañana?") == ("say", "¿Qué tal, mañana?")


def test_wow_forever_does_not_route_invite(wow_forever):
    # Invite is only a channel in the Castellano preset; other presets keep the phrase as text.
    service = make_service(wow_forever, transcription_language=None)
    channel, message = service.parse_channel_and_text("invitar a Juan")
    assert channel == "say"
    assert message == "invitar a Juan"


def test_invite_is_not_remembered_as_last_channel(castellano):
    calls = []
    service = make_service(castellano, remember_last_channel=True,
                           channel_rememberer=calls.append)
    with patch("subprocess.run", return_value=MagicMock(returncode=0)):
        assert service.send_to_wow_chat("invitar a Juan")
    assert service.last_channel is None
    assert calls == []


@patch("subprocess.run")
def test_invite_is_not_remembered_on_review_confirm_path(mock_run, castellano):
    mock_run.return_value = MagicMock(returncode=0)
    calls = []
    service = make_service(castellano, review_mode=True, remember_last_channel=True,
                           channel_rememberer=calls.append)
    service.queue_transcription("invitar a Juan")
    draft = service.pending_snapshot()
    assert draft["channel"] == "invite"
    assert service.confirm_pending(draft["id"])
    assert service.last_channel is None
    assert calls == []


# ---------------------------------------------------------------------------
# Spanish spoken punctuation
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("text, expected", [
    ("abre interrogación cómo estás", "¿cómo estás"),
    ("hola abre interrogación qué tal cierra interrogación", "hola ¿qué tal?"),
    ("abre exclamación vamos cierra exclamación", "¡vamos!"),
    ("Abre Interrogación ñandú", "¿ñandú"),
    ("abre   interrogacion   niño", "¿niño"),
    ("sin comandos, ¿verdad?", "sin comandos, ¿verdad?"),
    ("abre interrogación, cómo estás", "¿cómo estás"),
    ("hola abre interrogación, qué tal cierra interrogación", "hola ¿qué tal?"),
    ("qué tal, cierra interrogación", "qué tal?"),
    ("abre exclamación, vamos cierra exclamación", "¡vamos!"),
])
def test_spanish_punctuation_commands(text, expected):
    assert _replace_spanish_spoken_punctuation(text) == expected


def test_spanish_punctuation_requires_spanish_language_and_setting(castellano, wow_forever):
    on = make_service(castellano, spoken_punctuation=True)
    off = make_service(castellano, spoken_punctuation=False)
    # A preset without a forced language follows the user's setting.
    english = make_service(wow_forever, spoken_punctuation=True, transcription_language="en")
    assert on._spanish_punctuation_active()
    assert not off._spanish_punctuation_active()
    assert not english._spanish_punctuation_active()


# ---------------------------------------------------------------------------
# Forced language and command generation
# ---------------------------------------------------------------------------

def test_castellano_preset_overrides_the_user_language(castellano):
    service = make_service(castellano, transcription_language="en")
    assert service.transcription_language == "es"


def test_other_presets_keep_the_user_language(castellano, wow_forever):
    service = make_service(castellano, transcription_language="fr")
    service.set_preset(wow_forever)
    assert service.transcription_language == "fr"
    service.set_preset(castellano)
    assert service.transcription_language == "es"


def test_language_change_is_ignored_while_castellano_is_active(castellano):
    service = make_service(castellano)
    service.set_transcription_options("de")
    assert service.transcription_language == "es"


@patch("subprocess.run")
def test_party_sends_slash_p_with_accents_and_enye(mock_run, castellano):
    mock_run.return_value = MagicMock(returncode=0)
    assert make_service(castellano).send_to_wow_chat("grupo, ¡mañana sí!")
    assert PASTED_TEXT == ["/p ¡mañana sí!"]


@patch("subprocess.run")
def test_guild_sends_slash_g(mock_run, castellano):
    mock_run.return_value = MagicMock(returncode=0)
    assert make_service(castellano).send_to_wow_chat("hermandad, ¿quién viene?")
    assert PASTED_TEXT == ["/g ¿quién viene?"]


@patch("subprocess.run")
def test_reply_sends_slash_r(mock_run, castellano):
    mock_run.return_value = MagicMock(returncode=0)
    assert make_service(castellano).send_to_wow_chat("responder ¡sí, claro!")
    assert PASTED_TEXT == ["/r ¡sí, claro!"]


@patch("subprocess.run")
def test_invite_sends_slash_invite_with_one_name(mock_run, castellano):
    mock_run.return_value = MagicMock(returncode=0)
    assert make_service(castellano).send_to_wow_chat("invitar a Iñigo por favor")
    assert PASTED_TEXT == ["/invite Iñigo"]


@patch("subprocess.run")
def test_invite_with_explicit_channel_still_formats_name(mock_run, castellano):
    mock_run.return_value = MagicMock(returncode=0)
    assert make_service(castellano).send_to_wow_chat("maria", channel="invite")
    assert PASTED_TEXT == ["/invite Maria"]


@patch("subprocess.run")
def test_invite_without_name_sends_nothing(mock_run, castellano):
    svc = make_service(castellano)
    assert not svc.send_to_wow_chat("invitar a")
    assert svc._injection_error == "No player name was heard after the invite phrase."
    assert not svc.send_to_wow_chat("   ", channel="invite")
    mock_run.assert_not_called()
    assert PASTED_TEXT == []
