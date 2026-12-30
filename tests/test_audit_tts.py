"""Regression tests for TTS cache GC, playback error wrapping, and learn-screen TTS races."""

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from learning_app.data import repository
from learning_app.data.app_data import add_new_file, save_set
from learning_app.data.constants import (
    EXAMPLE_SENTENCE_COLUMN,
    StatsColumns,
    WordDefinitions,
)
from learning_app.data.file_path_manager import FilePathManager
from learning_app.tts.cache import TtsCache
from learning_app.tts.provider import TtsError, TtsNetworkError, TtsProvider
from learning_app.tts.service import TtsService, garbage_collect_tts_cache
from learning_app.tts.texts import collect_speakable_texts
from learning_app.ui.app_session import AppSession
from learning_app.ui.components.word_definition_field import WordDefinitionField


class _FakeProvider(TtsProvider):
    name = "fake"
    voice = "test"

    def __init__(self, audio: bytes = b"ID3fake-mp3"):
        self.audio = audio

    async def synthesize(self, text: str, language: str) -> bytes:
        return self.audio


def _setup_temp_storage(tmp_path: Path, monkeypatch) -> Path:
    data_dir = tmp_path / "app_data"
    data_dir.mkdir()
    monkeypatch.setattr(FilePathManager, "_data_dir", str(data_dir))
    monkeypatch.setattr(FilePathManager, "_temp_dir", str(tmp_path / "temp"))
    monkeypatch.setattr(FilePathManager, "_initialized", False)
    repository.reset_storage()
    FilePathManager.initialize()
    return data_dir


@pytest.mark.asyncio
async def test_collect_speakable_texts_keeps_slash_split_example_sentences_in_cache(
    tmp_path, monkeypatch
):
    """Example sentences containing '/' outside braces must survive TTS cache GC."""
    _setup_temp_storage(tmp_path, monkeypatch)
    save_set(
        pd.DataFrame(
            {
                WordDefinitions.DEFINITION.value: ["toggle"],
                WordDefinitions.WORD.value: ["switch"],
                EXAMPLE_SENTENCE_COLUMN: ["Flip the {main} on/off switch."],
                StatsColumns.CORRECT_ANSWERS.value: [0],
                StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: [False],
                StatsColumns.GOOD_ANSWER.value: [False],
                StatsColumns.WORD_TO_LEARN.value: [False],
            }
        ),
        "slash_example_definitions.csv",
    )
    add_new_file("slash_example_definitions.csv", "Slash Example")

    cache = TtsCache(tmp_path / "tts_cache")
    service = TtsService(_FakeProvider(), cache=cache)

    paths = await service.resolve_paths("Flip the main on/off switch.", "en")
    assert len(paths) == 2

    live = collect_speakable_texts()
    assert ("Flip the main on", "en") in live
    assert ("off switch.", "en") in live

    removed = garbage_collect_tts_cache(cache)
    assert removed == 0
    assert all(p.is_file() for p in paths)


@pytest.mark.asyncio
async def test_word_definition_field_cancels_and_ignores_stale_tts_on_advance_and_unmount(
    tmp_path, monkeypatch
):
    """Advancing to the next card or unmounting must cancel TTS and ignore stale errors/button unlocks."""
    _setup_temp_storage(tmp_path, monkeypatch)
    save_set(
        pd.DataFrame(
            {
                WordDefinitions.DEFINITION.value: ["first def", "second def"],
                WordDefinitions.WORD.value: ["first", "second"],
                StatsColumns.CORRECT_ANSWERS.value: [0, 0],
                StatsColumns.GOOD_ANSWERS_IN_A_ROW.value: [False, False],
                StatsColumns.GOOD_ANSWER.value: [False, False],
                StatsColumns.WORD_TO_LEARN.value: [False, False],
            }
        ),
        "race_definitions.csv",
    )
    add_new_file("race_definitions.csv", "Race")

    snacks: list[str] = []
    page = SimpleNamespace(
        show_dialog=lambda dlg: snacks.append(getattr(getattr(dlg, "content", None), "value", "")),
        run_task=lambda *a, **k: None,
        update=lambda: None,
        platform=None,
    )
    screen = WordDefinitionField("race_definitions.csv", page=page, session=True)
    screen.update = lambda: None
    screen.word.update = lambda: None
    screen.pb.update = lambda: None
    screen.words.draw_index_group()
    screen.set_next_word()

    cancel_calls = []
    monkeypatch.setattr(AppSession, "cancel_speech", classmethod(lambda cls: cancel_calls.append(1)))

    # Card 1 starts speaking and blocks on gate_1; then user advances to Card 2 before gate_1 fails.
    gate_1 = asyncio.Event()
    gate_2 = asyncio.Event()
    call_num = {"n": 0}

    async def fake_speak(text, language):
        call_num["n"] += 1
        if call_num["n"] == 1:
            await gate_1.wait()
            raise TtsNetworkError("offline")
        await gate_2.wait()

    monkeypatch.setattr(AppSession, "speak", fake_speak)

    screen._set_speak_unlocked(True)
    task_1 = asyncio.create_task(screen._speak_current_word(notify_errors=True))
    await asyncio.sleep(0)
    assert screen.speakButton.disabled is True

    # Advance to Card 2 -> should cancel speech!
    screen.set_next_word()
    assert len(cancel_calls) >= 1

    # Card 2 unlocks and starts speaking.
    screen._set_speak_unlocked(True)
    task_2 = asyncio.create_task(screen._speak_current_word(notify_errors=True))
    await asyncio.sleep(0)
    assert screen.speakButton.disabled is True

    # Now Card 1's stale speak call fails with TtsNetworkError.
    gate_1.set()
    await task_1

    assert snacks == [], f"Stale TTS error showed snackbar after advancing: {snacks}"
    assert screen.speakButton.disabled is True, "Stale finally re-enabled speakButton while Card 2 is speaking!"

    # Unmount cancels speech as well.
    prev_cancels = len(cancel_calls)
    screen.will_unmount()
    assert len(cancel_calls) > prev_cancels

    gate_2.set()
    await task_2


@pytest.mark.asyncio
async def test_playback_and_cache_write_failures_raise_tts_error(tmp_path, monkeypatch):
    """Playback exceptions in AppSession.speak and disk errors in TtsService must raise TtsError."""
    _setup_temp_storage(tmp_path, monkeypatch)

    class _FailingAudio:
        def __init__(self):
            self.src = None
            self.on_state_change = None

        async def play(self):
            raise RuntimeError("audio device unavailable")

    cache = TtsCache(tmp_path / "tts_cache")
    service = TtsService(_FakeProvider(), cache=cache)
    page = SimpleNamespace(services=[])
    AppSession.set_page(page)
    AppSession.init_tts(page, service=service, player=_FailingAudio())
    try:
        with pytest.raises(TtsError):
            await AppSession.speak("hello", "en")
    finally:
        AppSession._page = None
        AppSession._tts_service = None
        AppSession._tts_player = None
        AppSession._tts_retain = []
        AppSession._tts_mounted = False
        AppSession._speak_generation = 0
        AppSession._playback_done = None
        AppSession._src_loaded = None

    # Simulate cache disk write error (e.g. disk full / read-only).
    def broken_put(*_args, **_kwargs):
        raise OSError("No space left on device")

    monkeypatch.setattr(cache, "put", broken_put)
    with pytest.raises(TtsError):
        await service.resolve_path("newphrase", "en")


@pytest.mark.asyncio
async def test_pause_player_swallows_flet_exception():
    """Background pause tasks triggered by cancel_speech must swallow FletException cleanly."""
    from flet import FletException

    class _BrokenPausePlayer:
        async def pause(self):
            raise FletException("detached audio service")

    await AppSession._pause_player(_BrokenPausePlayer())
