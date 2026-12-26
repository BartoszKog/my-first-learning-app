import flet as ft

from learning_app.data.constants import MAX_ROWS
from learning_app.ui.app_theme import AppTheme
from learning_app.ui.layout_metrics import LayoutMetrics
from learning_app.ui.routable_screen import RoutableScreenMixin


class InfoControl(RoutableScreenMixin, ft.Container):
    GRAPH_LIGHT_ASSET = "graph_light.png"
    GRAPH_DARK_ASSET = "graph_dark.png"

    @classmethod
    def graph_asset_for_theme(cls) -> str:
        """Return the transparent algorithm graph matching the active theme."""
        return cls.GRAPH_DARK_ASSET if AppTheme.is_dark_mode() else cls.GRAPH_LIGHT_ASSET

    @classmethod
    def build_markdown_text(cls) -> str:
        graph_asset = cls.graph_asset_for_theme()
        return f"""
# About the App

This app is designed for effective learning of words and definitions. It allows you to import your own study sets, track your progress, and export data.

# Learning Algorithm

The app utilizes a learning algorithm visualized in the following graph:

![Learning Algorithm]({graph_asset})

## Word Learning Queue

Words are queued for learning according to the following states:

- **Unverified** (`0/0/0`): Words that have not yet been verified.
- **Unknown** (`0/0/1`): Words answered incorrectly recently; prioritized on the very next round.
- **Unconfirmed** (`1/0/0`): Clean words answered correctly once (1 of 2); confirmed after about 2 rounds.
- **Relearning** (`1/0/1`, `1/1/1`): Words with a prior mistake that need 3 consecutive correct answers to become Known.
- **Known** (`1/1/0`): Confirmed words (2 correct in a row without mistakes, or 3 in a row after a mistake). Once Known, they leave the learning queue.

The process of queuing words for each round (up to `queue_size` cards) keeps the active in-progress pool capped at `3 × queue_size`:
1. **Due active cards** enter first based on difficulty cooldowns: **Unknown** (`0/0/1`) immediately, **Relearning 1/3** (`1/0/1`) after about 1 round, and **Unconfirmed** (`1/0/0`) or **Relearning 2/3** (`1/1/1`) after about 2 rounds.
2. **Unverified** (`0/0/0`) cards fill remaining slots while the active pool is below `3 × queue_size`.
3. If more cards are still needed, remaining active cards are added oldest-first.

When **Retype until correct** is enabled, a wrong answer advances with **Next** and the missed card returns later in the same session until typed correctly. On word-formation cards, already-correct fields stay filled and locked when the card returns. The session progress bar moves by the share of fields newly answered correctly on that check (one of four fields is 0.25) and still totals 1 when every field is correct.

### Explanation of State Codes (0/0/0)

The state codes (e.g., 0/0/0) represent the following attributes of a word:
- The first digit indicates whether the word was answered correctly in the last attempt (0 for no, 1 for yes).
- The second digit indicates whether the word has at least two consecutive correct answers (0 for no, 1 for yes).
- The third digit indicates whether the word is on the 3-streak learning path after a mistake (0 for no, 1 for yes).

For example:
- **0/0/1**: Answered incorrectly recently and prioritized for the next round.
- **1/0/0**: Answered correctly once with no mistakes (1 of 2 toward Known).
- **1/0/1** / **1/1/1**: Relearning after a mistake (1 of 3 and 2 of 3 toward Known).

### Progress Columns

The app stores each set in a local database. Import and export use these column names:
- `correct_answers`: number of correct answers (integer)
- `good_answers_in_a_row`: whether there were several consecutive correct answers (boolean)
- `good_answer`: whether the last answer was correct (boolean)
- `word_to_learn`: whether the word requires learning (boolean)
- `checks`: how many times the card was graded (integer, optional on import)

# Daily SRS Reviews

Once a card reaches **Known** (`1/1/0`), it automatically enters **Daily reviews** starting the next study day (study days roll over at 04:00 local time):

- **Flashcard sessions**: Reveal the answer and rate your recall with **Again**, **Hard**, **Good**, or **Easy** (SM-2 spaced repetition). On desktop you can press `Space` / `Ctrl+Enter` to reveal, `1`–`4` to rate, `Ctrl+Z` to undo, and `Ctrl+S` to pronounce definition words.
- **Daily limits & Review more**: Configure daily new-card and review-card caps in **Settings**, or continue past the daily cap using **Review more**.
- **Flexible management**: Include or exclude entire sets (in **Daily reviews** or **Set settings**), exclude or restore individual cards, and view streaks, maturity, retention, and 14-day forecast charts. Existing review schedules are kept even if you edit card text or reset a set's learning progress.

## Import File Formats

Import and export use two CSV shapes:

### 1. `_words.csv` Files
These files contain words categorized by parts of speech:
- `verb`: verb
- `person`: person
- `thing`: noun
- `adjective`: adjective
- `adverb`: adverb

### 2. `_definitions.csv` Files
These files contain definitions and their corresponding words:
- `definition`: definition
- `word`: corresponding word
- `example_sentence` (optional): an example with each answer inside braces, such as `Please {{turn}} the lights {{off}}.` A gap can be one word or a phrase, as in `{{on purpose}}`. Use another pair when sentence words sit between the answers, as in `I {{keep}} him {{in line}}.` Use `{{keep/keeps}}` when one gap accepts more than one form. Leave the cell empty when the card has no example. One sentence can contain up to four gaps. Before you answer, each pair is one blank `_____`.

By default the example appears as Hint before Check, with one `_____` per pair of braces, and typing the gap texts in order also counts as correct while those blanks are on screen. Switch to after Check, or turn this off, in Settings or in that set's settings.

### File Size Limitation
Each learning set cannot contain more than {MAX_ROWS} items. Files with more rows than this limit cannot be imported, and you cannot create sets larger than this value.

### Statistics Columns (Optional)
Both file types can include statistics columns, which were previously mentioned and are used to track learning progress:
- `correct_answers` (integer)
- `good_answers_in_a_row` (boolean)
- `good_answer` (boolean)
- `word_to_learn` (boolean)
- `checks` (integer, optional; when it is missing and you keep statistics, it is copied from `correct_answers`)

### Sample CSV File
```csv
,definition,word,example_sentence
0,"1 number",one,She has {{one}} brother.
1,"2 number",two,
```

### Tips
- Ensure your CSV files have the correct format and appropriate columns.
- Data import/export is available from the app's main menu.
- From **Settings**, you can use **Add demo sets** to install three sample learning sets (word formation, English definitions, and English–Polish). They behave like normal sets: delete any of them anytime; tapping Add again only installs the ones that are missing.
- Words marked as "learned" will appear less frequently.
- The app automatically prioritizes words you find challenging.
- For definitions with multiple correct answers or word forms, you can use the slash symbol (/) to separate them. For example: "go/goes/went". During a learning session, entering any one of these words will be marked as correct.

## Source Code

If you are interested in the source code of this application, please visit our repository on [GitHub](https://github.com/BartoszKog/my-first-learning-app)

---

*Application created with the Flet framework (Flutter + Python)*
    """

    def __init__(self):
        super().__init__()

        # Create markdown component
        markdown = ft.Markdown(
            self.build_markdown_text(),
            on_tap_link=lambda e: e.page.launch_url(e.data),
            extension_set=ft.MarkdownExtensionSet.GITHUB_FLAVORED,
        )

        self.content = ft.ListView(
            controls=[markdown],
            expand=True,
            spacing=10,
            padding=10,
            auto_scroll=False,
        )
        self.expand = True

    def apply_layout(self, metrics: LayoutMetrics | None = None):
        metrics = self.resolve_layout_metrics(metrics)
        self.width = metrics.body_width
        self.update_if_mounted()
