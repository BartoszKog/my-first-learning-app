import flet as ft
import pandas as pd

from learning_app.data.app_data import (
    AppData,
    get_kind_of_file_and_validate,
    set_default_progress,
)
from learning_app.data.constants import (
    CARD_ID_COLUMN,
    CHECKS_COLUMN,
    EXAMPLE_SENTENCE_COLUMN,
    LAST_CHECKED_AT_COLUMN,
    LAST_CHECKED_STEP_COLUMN,
    STREAK_COLUMN,
    PartsOfSpeech,
    StatsColumns,
    WordDefinitions,
)
from learning_app.data.example_sentence import (
    display_form,
    filled_sentence,
    preview_parts,
)
from learning_app.data.learning_stats_service import (
    STATE_KNOWN,
    STATE_LEARNING,
    STATE_ONE_STEP,
    STATE_RETRY,
    STATE_TO_LEARN,
    classify_card_state,
    count_mastery_from_frame,
)
from learning_app.data.set_settings import EffectiveSetSettings, effective_set_settings
from learning_app.tts import TtsError, TtsNetworkError
from learning_app.ui.app_session import AppSession
from learning_app.ui.app_theme import AppTheme
from learning_app.ui.components.learning_charts import (
    RETRY_COLOR_DARK,
    SetMasteryBar,
    make_dot_chip,
    state_color,
)
from learning_app.ui.keyboard_shortcuts import (
    pop_ctrl_enter_action,
    push_ctrl_enter_action,
)
from learning_app.ui.layout_host import control_is_on_page
from learning_app.ui.layout_metrics import LayoutMetrics, LayoutMetricsStore
from learning_app.ui.navigation import go_back, push_view
from learning_app.ui.page_functions import create_alert_dialog
from learning_app.ui.route_paths import (
    SET_LEARN_SESSION_ROUTE,
    SET_SETTINGS_ROUTE,
    SET_STATS_ROUTE,
)

BORDERS = {
    STATE_TO_LEARN: ft.Border.all(1.5, ft.Colors.BLUE_GREY_700),
    STATE_RETRY: ft.Border.all(1.5, RETRY_COLOR_DARK),
    STATE_LEARNING: ft.Border.all(1.5, ft.Colors.ORANGE_400),
    STATE_ONE_STEP: ft.Border.all(1.5, ft.Colors.ORANGE_400),
    STATE_KNOWN: ft.Border.all(1.5, ft.Colors.GREEN_ACCENT_700),
}


def _status_border(status: str) -> ft.Border:
    """Return a new status border at the active theme width and color.

    Cards must not share the ``BORDERS`` objects. Those templates stay at the
    dark-mode width, and mutating them only showed up the next time a card
    was built. ``1 step left`` cards share the orange ``Learning`` border so
    users cannot peek at which specific cards are one step away from ``Known``.
    ``Known`` cards keep the classic ``GREEN_ACCENT_700`` border.
    """
    width = 1.5 if AppTheme.is_dark_mode() else 3
    if status == STATE_KNOWN:
        return ft.Border.all(width, ft.Colors.GREEN_ACCENT_700)
    visual_status = STATE_LEARNING if status == STATE_ONE_STEP else status
    return ft.Border.all(width, state_color(visual_status, for_border=True))


_HARDEST_LABEL = "Hardest"
_EMPTY_HARDEST_MESSAGE = "No mistakes yet."
_COMPACT_ACTION_BAR_THRESHOLD = 340
_MASTERY_COLLAPSE_SCROLL_PX = 120.0
_MASTERY_EXPAND_TOP_PX = 60.0
_MASTERY_UP_EXPAND_DELTA_PX = 45.0
_MASTERY_DOWN_COLLAPSE_DELTA_PX = 45.0
_MASTERY_MIN_SCROLL_EXTENT_PX = 180.0

FILTER_CHIP_KEYS: tuple[str, ...] = (
    "All",
    "Previous session",
    _HARDEST_LABEL,
    STATE_RETRY,
    STATE_LEARNING,
    STATE_TO_LEARN,
    STATE_KNOWN,
)

COLORS_CHECKS = {
    "All": ft.Colors.TEAL_300,
    "Previous session": ft.Colors.AMBER_400,
    _HARDEST_LABEL: ft.Colors.RED_400,
    STATE_RETRY: RETRY_COLOR_DARK,
    STATE_LEARNING: ft.Colors.ORANGE_400,
    STATE_TO_LEARN: ft.Colors.BLUE_GREY_400,
    STATE_KNOWN: ft.Colors.TEAL_400,
}


def _chip_dot_color(key: str) -> str:
    if key in {STATE_KNOWN, STATE_LEARNING, STATE_RETRY, STATE_TO_LEARN}:
        return state_color(key)
    dark = AppTheme.is_dark_mode()
    if key == "All":
        return ft.Colors.TEAL_300 if dark else ft.Colors.TEAL_700
    if key == "Previous session":
        return ft.Colors.AMBER_400 if dark else ft.Colors.AMBER_700
    if key == _HARDEST_LABEL:
        return ft.Colors.RED_400 if dark else ft.Colors.RED_600
    return COLORS_CHECKS.get(key, ft.Colors.BLUE_GREY_400)

_LABEL_COLOR = ft.Colors.BLUE_GREY_500
_GAP_COLOR_DARK = ft.Colors.TEAL_200
_GAP_COLOR_LIGHT = ft.Colors.BLUE_ACCENT_700
_SPEAKER_RESERVE_PX = 40
_WORD_FORMATION_COLUMNS = frozenset(member.value for member in PartsOfSpeech)
_DEFINITION_CONTENT_COLUMNS = frozenset(member.value for member in WordDefinitions)


def _is_blank_cell(value) -> bool:
    return value is None or str(value).strip() in ("", "nan")


def _non_negative_int(row: pd.Series, column: str) -> int:
    if column not in row.index:
        return 0
    value = row[column]
    if value is None:
        return 0
    try:
        if pd.isna(value):
            return 0
        return max(int(value), 0)
    except (TypeError, ValueError):
        return 0


def _card_mistake_stats(row: pd.Series) -> tuple[int, int, int]:
    """Return ``(mistakes, correct, checks)`` clamped to non-negative ints."""
    checks = _non_negative_int(row, CHECKS_COLUMN)
    correct = _non_negative_int(row, StatsColumns.CORRECT_ANSWERS.value)
    mistakes = max(checks - correct, 0)
    return mistakes, correct, checks


def _format_mistake_footer(mistakes: int, checks: int) -> str:
    noun = "mistake" if mistakes == 1 else "mistakes"
    effective_correct = max(checks - mistakes, 0)
    pct = round(effective_correct / checks * 100) if checks > 0 else 0
    return f"{mistakes} {noun} · {pct}% correct"


def _hardest_rows(words: pd.DataFrame) -> list[tuple[object, pd.Series]]:
    ranked: list[tuple[tuple[int, float], object, pd.Series]] = []
    for index, row in words.iterrows():
        mistakes, _correct, checks = _card_mistake_stats(row)
        if mistakes < 1:
            continue
        accuracy = max(checks - mistakes, 0) / checks
        ranked.append(((-mistakes, accuracy), index, row))
    ranked.sort(key=lambda item: item[0])
    return [(index, row) for _key, index, row in ranked]


def _speaker_enabled_for(column: str, settings: EffectiveSetSettings) -> bool:
    if column in _WORD_FORMATION_COLUMNS:
        return settings.speakers_word_formations
    if column == WordDefinitions.WORD.value:
        return settings.speakers_word
    if column == WordDefinitions.DEFINITION.value:
        return settings.speakers_definition
    if column == EXAMPLE_SENTENCE_COLUMN:
        return settings.speakers_example
    return False


def _example_spans(sentence: str, char_threshold: float) -> list[ft.TextSpan]:
    """Filled example, with each answer in its own span.

    Wrapping replaces a space with a newline and keeps the same length, so
    the gap marks still line up with the wrapped text.
    """
    pieces: list[tuple[str, bool]] = []
    for piece in preview_parts(sentence):
        if piece.is_gap:
            pieces.append((display_form(piece.text), True))
        elif piece.text:
            pieces.append((piece.text, False))
    plain = "".join(text for text, _is_gap in pieces)
    wrapped = _wrap_space_cell(plain, char_threshold)
    if len(wrapped) != len(plain):
        return [ft.TextSpan(text=wrapped)]
    mask: list[bool] = []
    for text, is_gap in pieces:
        mask.extend([is_gap] * len(text))
    color = _GAP_COLOR_DARK if AppTheme.is_dark_mode() else _GAP_COLOR_LIGHT
    gap_style = ft.TextStyle(weight=ft.FontWeight.BOLD, color=color)
    spans: list[ft.TextSpan] = []
    start = 0
    for index in range(1, len(wrapped) + 1):
        if index == len(wrapped) or mask[index] != mask[start]:
            spans.append(
                ft.TextSpan(
                    text=wrapped[start:index],
                    style=gap_style if mask[start] else None,
                )
            )
            start = index
    return spans


def _wrap_slash_cell(text: str, char_threshold: float) -> str:
    if len(text) <= char_threshold:
        return text
    parts = text.split("/")
    wrapped = parts[0]
    for part in parts[1:]:
        wrapped += "/\n" + part
    return wrapped


def _wrap_space_cell(text: str, char_threshold: float) -> str:
    if len(text) <= char_threshold:
        return text
    list_words = text.split(" ")
    new_word = list_words[0]
    current_line = list_words[0]
    for word_l in list_words[1:]:
        real_last_line = current_line.split("\n")[-1]
        if len(real_last_line + " " + word_l) > char_threshold:
            if "\n" not in word_l:
                new_word += "\n" + word_l
            current_line = word_l
        else:
            new_word += " " + word_l
            current_line += " " + word_l
    return new_word


class WordContainer(ft.Container):
    def __init__(
        self,
        words_row,
        width,
        was_in_previous_session=False,
        settings: EffectiveSetSettings | None = None,
        show_mistake_stats: bool = False,
    ):
        super().__init__()
        # checking if the row have correct columns
        stats_columns = [
            StatsColumns.CORRECT_ANSWERS.value,
            StatsColumns.GOOD_ANSWER.value,
            StatsColumns.GOOD_ANSWERS_IN_A_ROW.value,
            StatsColumns.WORD_TO_LEARN.value,
        ]

        columns_words = [
            PartsOfSpeech.VERB.value,
            PartsOfSpeech.PERSON.value,
            PartsOfSpeech.THING.value,
            PartsOfSpeech.ADJECTIVE.value,
            PartsOfSpeech.ADVERB.value,
        ]

        columns_definitions = [
            WordDefinitions.DEFINITION.value,
            WordDefinitions.WORD.value,
        ]

        columns_words.extend(stats_columns)
        columns_definitions.extend(stats_columns)

        assert (
            all(col in words_row.index for col in columns_words)
            or all(col in words_row.index for col in columns_definitions)
        ), "The row must have correct columns."

        self.padding = 10

        # indicating state across the 5 canonical learning stages
        self.border_radius = 5

        self.card_state = classify_card_state(
            words_row[StatsColumns.GOOD_ANSWER.value],
            words_row[StatsColumns.GOOD_ANSWERS_IN_A_ROW.value],
            words_row[StatsColumns.WORD_TO_LEARN.value],
        )
        self.to_learn = self.card_state == STATE_TO_LEARN
        self.retry = self.card_state == STATE_RETRY
        self.learning = self.card_state == STATE_LEARNING
        self.one_step_left = self.card_state == STATE_ONE_STEP
        self.known = self.card_state == STATE_KNOWN

        self.in_previous_session = was_in_previous_session
        self._settings = settings
        self.border = _status_border(self.card_state)

        mistakes, _correct, checks = _card_mistake_stats(words_row)

        # dropping NaN values
        words_row = words_row.dropna()

        non_content_columns = set(stats_columns) | {
            CHECKS_COLUMN,
            CARD_ID_COLUMN,
            STREAK_COLUMN,
            LAST_CHECKED_STEP_COLUMN,
            LAST_CHECKED_AT_COLUMN,
        }
        for _col in list(words_row.index):
            if _col in non_content_columns:
                continue
            _val = words_row[_col]
            if not isinstance(_val, str):
                words_row[_col] = str(_val)

        # creating dictionary with index names where the length of the index name is equal to the max length
        dict_index_names = {  # it is used to make the columns the same width
            PartsOfSpeech.VERB.value: "Verb         ",
            PartsOfSpeech.PERSON.value: "Person     ",
            PartsOfSpeech.THING.value: "Thing       ",
            PartsOfSpeech.ADJECTIVE.value: "Adjective ",
            PartsOfSpeech.ADVERB.value: "Adverb    ",
            WordDefinitions.DEFINITION.value: "Definition ",
            WordDefinitions.WORD.value: "Word        ",
            EXAMPLE_SENTENCE_COLUMN: "Example   ",
        }

        Column_with_words = ft.Column()

        for word in words_row.index:
            if word in stats_columns or word not in dict_index_names:
                continue
            original = words_row[word]
            spoken = original
            if word == EXAMPLE_SENTENCE_COLUMN:
                spoken = filled_sentence(str(original))
            if _is_blank_cell(spoken):
                continue
            show_speaker = (
                self._settings is not None
                and _speaker_enabled_for(word, self._settings)
            )
            wrap_width = width - _SPEAKER_RESERVE_PX if show_speaker else width
            char_threshold = 20 / 250 * wrap_width
            if word == EXAMPLE_SENTENCE_COLUMN:
                value = ft.Text(
                    spans=_example_spans(str(original), char_threshold),
                    expand=True,
                )
            else:
                if word in _DEFINITION_CONTENT_COLUMNS:
                    display = _wrap_space_cell(spoken, char_threshold)
                else:
                    display = _wrap_slash_cell(spoken, char_threshold)
                value = ft.Text(display, expand=True)
            row_controls = [
                ft.Text(dict_index_names[word], color=_LABEL_COLOR),
                value,
            ]
            if show_speaker:
                row_controls.append(
                    ft.IconButton(
                        icon=ft.Icons.VOLUME_UP,
                        icon_color=_LABEL_COLOR,
                        icon_size=16,
                        padding=0,
                        height=18,
                        visual_density=ft.VisualDensity.COMPACT,
                        size_constraints=ft.BoxConstraints(
                            min_width=18,
                            min_height=18,
                            max_width=18,
                            max_height=18,
                        ),
                        tooltip="Pronounce",
                        on_click=self._make_speak_handler(spoken),
                    )
                )
            Column_with_words.controls.append(
                ft.Row(
                    row_controls,
                    spacing=4,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                )
            )

        if show_mistake_stats and mistakes > 0:
            Column_with_words.controls.append(
                ft.Container(
                    content=ft.Text(
                        _format_mistake_footer(mistakes, checks),
                        size=12,
                        color=_LABEL_COLOR,
                    ),
                    padding=ft.Padding.only(top=4),
                )
            )

        self.content = Column_with_words

    def _make_speak_handler(self, text: str):
        async def on_click(e):
            await self._speak_cell(e, text)

        return on_click

    async def _speak_cell(self, e, text: str):
        try:
            language = self._settings.language if self._settings is not None else "en"
            await AppSession.speak(text, language)
        except TtsNetworkError:
            self._show_tts_error(
                getattr(e, "page", None),
                "Could not play pronunciation. Check your internet connection.",
            )
        except TtsError:
            self._show_tts_error(
                getattr(e, "page", None),
                "Could not play pronunciation.",
            )

    def _show_tts_error(self, page, message: str) -> None:
        if page is None:
            return
        page.show_dialog(ft.SnackBar(content=ft.Text(message)))

    def is_to_learn(self):
        return self.to_learn

    def is_retry(self):
        return self.retry

    def is_learning(self):
        return self.learning

    def is_one_step_left(self):
        return self.one_step_left

    def is_known(self):
        return self.known

    def is_learned(self):
        return bool(not self.to_learn and not self.known)

    def was_in_previous_session(self):
        return self.in_previous_session


class WordListMenu(ft.Column):
    def __init__(self, file_name: str = "data_words.csv", width: int = 250, on_back=lambda: None):
        super().__init__()
        self.expand = True
        self.file_name = file_name
        self._content_width = width
        self.horizontal_alignment = ft.CrossAxisAlignment.CENTER

        self.kind = get_kind_of_file_and_validate(file_name)

        self.words = AppData(file_name)
        self.dict_filter_chips: dict[str, ft.Chip] = {}
        self._selected_filter: str = "All"

        for key in FILTER_CHIP_KEYS:
            self.dict_filter_chips[key] = make_dot_chip(
                key,
                dot_color=_chip_dot_color(key),
                selected=(key == self._selected_filter),
                on_select=self._make_chip_handler(key),
            )

        self.filter_chips_row = ft.Container(
            width=width,
            height=48,
            content=ft.ListView(
                controls=[self.dict_filter_chips[key] for key in FILTER_CHIP_KEYS],
                horizontal=True,
                spacing=6,
            ),
        )

        self._last_scroll_px = 0.0
        self._last_max_extent: float | None = None
        self._up_scroll_accum = 0.0
        self._down_scroll_accum = 0.0
        self._expanded_mid_list = False

        self.mastery_bar = SetMasteryBar(
            count_mastery_from_frame(self.words.words),
            width=width,
            on_expand_request=self._on_mastery_manual_expand,
        )
        self.bp = self.mastery_bar

        def reset_progress_and_refresh(e):
            set_default_progress(self.file_name)
            self.words.refresh()
            self.refresh_content()

        self._reset_progress_and_refresh = reset_progress_and_refresh
        self._on_back = on_back

        def on_button_click(e):
            if e.control is self.start_button:
                self.start_learning(e.page)
            elif e.control in (self.back_button, self.compact_back_button):
                self._on_back()
                go_back(e.page)
            elif e.control is self.stats_button:
                push_view(e.page, SET_STATS_ROUTE, file=self.file_name)
            elif e.control is self.settings_button:
                push_view(e.page, SET_SETTINGS_ROUTE, file=self.file_name)

        self.start_button = ft.FilledButton(
            content="Start",
            icon=ft.Icons.PLAY_ARROW,
            on_click=on_button_click,
            tooltip="Start (Ctrl+Enter)",
        )
        self.back_button = ft.Button(
            content="Back",
            icon=ft.Icons.ARROW_BACK,
            on_click=on_button_click,
            tooltip="Back (Ctrl+B)",
        )
        def _circular_button(icon: ft.IconData, *, tooltip: str) -> ft.Button:
            return ft.Button(
                content=ft.Icon(icon, size=22),
                width=40,
                height=40,
                style=ft.ButtonStyle(
                    shape=ft.CircleBorder(),
                    padding=ft.Padding.all(0),
                ),
                on_click=on_button_click,
                tooltip=tooltip,
            )

        self.compact_back_button = _circular_button(
            ft.Icons.ARROW_BACK,
            tooltip="Back (Ctrl+B)",
        )
        self.stats_button = _circular_button(
            ft.Icons.BAR_CHART,
            tooltip="Set statistics",
        )
        self.settings_button = ft.FilledTonalIconButton(
            icon=ft.Icons.SETTINGS,
            on_click=on_button_click,
            tooltip="Set settings",
        )
        self.action_row = ft.Row(
            controls=[],
            alignment=ft.MainAxisAlignment.CENTER,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=8,
        )
        self._sync_action_bar(width)
        self._ctrl_enter_registered = False

        # scroll_interval=0 avoids Flet's leading-edge throttle dropping final px=0.0 events.
        self.lv = ft.ListView(
            expand=True,
            spacing=10,
            scroll_interval=0,
            on_scroll=self._on_list_scroll,
        )

        self.container = ft.Container(
            content=self.lv,
            padding=ft.Padding.symmetric(vertical=10, horizontal=0),
            width=width,
            expand=True,
        )

        self.controls = [
            self.mastery_bar,
            self.filter_chips_row,
            self.container,
            self.action_row,
        ]
        self._sync_filter_chip_labels()

    def _reset_mastery_scroll_state(self) -> None:
        self._last_scroll_px = 0.0
        self._last_max_extent = None
        self._up_scroll_accum = 0.0
        self._down_scroll_accum = 0.0
        self._expanded_mid_list = False
        self.mastery_bar.set_collapsed(False)

    def _on_mastery_manual_expand(self) -> None:
        self._up_scroll_accum = 0.0
        self._down_scroll_accum = 0.0
        self._expanded_mid_list = True

    @staticmethod
    def _suppress_event_auto_update() -> None:
        """Skip Flet's post-event full-page auto-update for the active callback.

        Marks this handler as having handled its own updates so ``after_event``
        skips ``page.update()`` and resets the flag immediately afterward, without
        mutating ``auto_update_enabled`` for any other handler or task.
        """
        try:
            _ = ft.context.page
        except RuntimeError:
            return
        ft.context.mark_update_called()

    def _on_list_scroll(self, e: ft.OnScrollEvent) -> None:
        # Flet 1.x auto-updates the entire page after any event handler that did not
        # call .update(). With scroll_interval=0, no-op scroll events would otherwise
        # run full-page tree diffs (~35-50 ms each), queueing UI clicks for seconds.
        # State transitions explicitly call SetMasteryBar.update() via set_collapsed().
        self._suppress_event_auto_update()

        pixels = float(getattr(e, "pixels", 0.0) or 0.0)
        max_extent = float(getattr(e, "max_scroll_extent", 0.0) or 0.0)

        # When collapsing/expanding resizes ListView, max_scroll_extent shifts and Flutter
        # may clamp pixels near the bottom; re-anchor without treating that clamp as scroll.
        extent_changed = (
            self._last_max_extent is not None
            and abs(max_extent - self._last_max_extent) > 0.5
        )
        self._last_max_extent = max_extent
        if extent_changed:
            self._last_scroll_px = pixels
            self._up_scroll_accum = 0.0
            self._down_scroll_accum = 0.0
            if pixels <= _MASTERY_EXPAND_TOP_PX and self.mastery_bar.collapsed:
                self._expanded_mid_list = False
                self.mastery_bar.set_collapsed(False)
            return

        delta = pixels - self._last_scroll_px
        self._last_scroll_px = pixels

        # Near the top of the list: always stay expanded.
        if pixels <= _MASTERY_EXPAND_TOP_PX:
            self._up_scroll_accum = 0.0
            self._down_scroll_accum = 0.0
            self._expanded_mid_list = False
            if self.mastery_bar.collapsed:
                self.mastery_bar.set_collapsed(False)
            return

        if delta < 0:
            self._up_scroll_accum += -delta
            self._down_scroll_accum = 0.0
        elif delta > 0:
            self._down_scroll_accum += delta
            self._up_scroll_accum = 0.0

        # Collapsed: expand anywhere in the list after scrolling up >= 45 px.
        if self.mastery_bar.collapsed:
            if self._up_scroll_accum >= _MASTERY_UP_EXPAND_DELTA_PX:
                self._up_scroll_accum = 0.0
                self._down_scroll_accum = 0.0
                self._expanded_mid_list = True
                self.mastery_bar.set_collapsed(False)
            return

        if max_extent < _MASTERY_MIN_SCROLL_EXTENT_PX:
            return

        # Expanded mid-list (via upward scroll or tap): re-collapse after scrolling down >= 45 px.
        if self._expanded_mid_list:
            if (
                self._down_scroll_accum >= _MASTERY_DOWN_COLLAPSE_DELTA_PX
                and pixels > _MASTERY_COLLAPSE_SCROLL_PX
            ):
                self._expanded_mid_list = False
                self._down_scroll_accum = 0.0
                self._up_scroll_accum = 0.0
                self.mastery_bar.set_collapsed(True)
            return

        if pixels > _MASTERY_COLLAPSE_SCROLL_PX and delta > 0:
            self._down_scroll_accum = 0.0
            self._up_scroll_accum = 0.0
            self.mastery_bar.set_collapsed(True)

    def _make_chip_handler(self, key: str):
        def _handler(_e=None):
            self.select_filter(key)

        return _handler

    def select_filter(self, key: str) -> None:
        """Select a canonical filter chip by key and refresh the card list."""
        if key not in self.dict_filter_chips:
            return
        self._selected_filter = key
        for chip_key, chip in self.dict_filter_chips.items():
            chip.selected = chip_key == key
        self._reset_mastery_scroll_state()
        self.__update_lv()

    def _sync_action_bar(self, width: float) -> None:
        compact = width < _COMPACT_ACTION_BAR_THRESHOLD
        back_ctrl: ft.Control = self.compact_back_button if compact else self.back_button
        self.action_row.controls = [
            back_ctrl,
            self.start_button,
            self.stats_button,
            self.settings_button,
        ]

    def _filter_counts(self) -> dict[str, int]:
        mastery = count_mastery_from_frame(self.words.words)
        prev_count = sum(
            1 for idx in self.words.words.index if self.words.was_this_index_drawn(idx)
        )
        hardest_count = len(_hardest_rows(self.words.words))
        return {
            "All": mastery.total,
            "Previous session": prev_count,
            _HARDEST_LABEL: hardest_count,
            STATE_RETRY: mastery.retry,
            STATE_LEARNING: mastery.learning + mastery.one_step_left,
            STATE_TO_LEARN: mastery.to_learn,
            STATE_KNOWN: mastery.known,
        }

    def _sync_filter_chip_labels(self) -> None:
        counts = self._filter_counts()
        for key, chip in self.dict_filter_chips.items():
            chip.label.value = f"{key} ({counts.get(key, 0)})"
            if isinstance(chip.leading, ft.Container):
                chip.leading.bgcolor = _chip_dot_color(key)

    def start_learning(self, page=None):
        page = page or self.page
        self.words.refresh()
        if self.words.are_all_words_learned():
            create_alert_dialog(
                page=page,
                title="Congratulations, all words learned!",
                content="If you want to start again, set the progress to 0.",
                close_button_text="Close",
                action_button_text="Set progress to 0",
                action_function=self._reset_progress_and_refresh,
            )
        else:
            push_view(page, SET_LEARN_SESSION_ROUTE, file=self.file_name)

    def _on_ctrl_enter(self, e):
        self.start_learning(e.page or self.page)

    def __update_lv(self):
        self.lv.controls.clear()
        self.words.refresh()
        self._sync_filter_chip_labels()
        selected_key = next(
            (key for key, chip in self.dict_filter_chips.items() if chip.selected),
            self._selected_filter,
        )
        self._selected_filter = selected_key
        self.__add_words_to_list_view(selected_key)
        if control_is_on_page(self):
            self.update()

    def __add_words_to_list_view(self, label):
        settings = effective_set_settings(self.file_name)
        if label == _HARDEST_LABEL:
            hardest = _hardest_rows(self.words.words)
            if not hardest:
                self.lv.controls.append(
                    ft.Container(
                        content=ft.Text(
                            _EMPTY_HARDEST_MESSAGE,
                            size=14,
                            color=_LABEL_COLOR,
                            text_align=ft.TextAlign.CENTER,
                        ),
                        alignment=ft.Alignment.CENTER,
                        padding=ft.Padding.only(top=24),
                    )
                )
                return
            for index, row in hardest:
                wc = WordContainer(
                    row,
                    width=self._content_width,
                    was_in_previous_session=self.words.was_this_index_drawn(index),
                    settings=settings,
                    show_mistake_stats=True,
                )
                self.lv.controls.append(wc)
            return

        for row in self.words.words.iterrows():
            is_in_previous_session = self.words.was_this_index_drawn(row[0])
            wc = WordContainer(
                row[1],
                width=self._content_width,
                was_in_previous_session=is_in_previous_session,
                settings=settings,
            )
            if self.__should_add_word(label, wc):
                self.lv.controls.append(wc)

    def __should_add_word(self, label, wc):
        return bool(
            label == "All"
            or (label == "Previous session" and wc.was_in_previous_session())
            or (label == STATE_RETRY and wc.is_retry())
            or (label == STATE_LEARNING and (wc.is_learning() or wc.is_one_step_left()))
            or (label == STATE_TO_LEARN and wc.is_to_learn())
            or (label == STATE_KNOWN and wc.is_known())
        )

    def __update_bp(self):
        self.mastery_bar.set_data(count_mastery_from_frame(self.words.words))
        if control_is_on_page(self):
            self.update()

    def did_mount(self):
        self.apply_layout()
        self.__update_lv()
        self.__update_bp()
        if not self._ctrl_enter_registered:
            push_ctrl_enter_action(self.page, self._on_ctrl_enter, owner=self)
            self._ctrl_enter_registered = True

    def will_unmount(self):
        if self._ctrl_enter_registered:
            pop_ctrl_enter_action(self.page, self._on_ctrl_enter)
            self._ctrl_enter_registered = False

    def apply_layout(self, metrics: LayoutMetrics | None = None):
        if metrics is None:
            metrics = LayoutMetricsStore.refresh(self.page)
        self._content_width = metrics.form_width
        self.container.width = metrics.form_width
        self.filter_chips_row.width = metrics.form_width
        self.mastery_bar.set_width(metrics.form_width)
        self._sync_action_bar(metrics.form_width)
        if control_is_on_page(self):
            self.update()

    def refresh_content(self):
        self.__update_lv()
        self.__update_bp()
        if control_is_on_page(self):
            self.update()
