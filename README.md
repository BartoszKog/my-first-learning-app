# 📚 Word Learning Application
<img src="src/assets/icon.png" alt="App Logo" width="100" height="100">

> _Effective tool for learning words and definitions based on intelligent repetition algorithms._

## 🚀 How to Run the Application

This project uses [uv](https://docs.astral.sh/uv/) for dependency management. Python 3.12+ is required.

```bash
uv sync
uv run flet run .
```

## Project Structure

The thin launcher `src/main.py` calls `ft.run` on the `learning_app` package
(under `src/`, as expected by Flet packaging):

```text
src/
  main.py                 # thin launcher: ft.run(learning_app.app.main)
  assets/                 # app icons / splash / bundled demo CSVs for flet build
  learning_app/
    app.py                # Flet application entrypoint
    data/                 # SQLite store, CSV import/export, file paths, demo sets, constants
    ui/
      components/         # reusable Flet controls
      screens/            # larger application screens and menus
    utils/                # small general helpers
tests/                    # tests (not packaged into the app)
```

## 📱 Android Release

You can also download the Android version of the application:

[![Download APK](https://img.shields.io/badge/Download-APK-green?style=for-the-badge&logo=android&logoColor=white)](https://github.com/BartoszKog/my-first-learning-app/releases/latest/download/learning-app.apk) 

## 📖 Documentation

Full developer documentation available on GitHub Pages:

[![Docs](https://img.shields.io/badge/Documentation-GitHub%20Pages-blue?style=for-the-badge)](https://bartoszkog.github.io/my-first-learning-app/)

## 📋 About the Application

This application was designed with effective vocabulary and definition learning in mind. It allows you to:

- ✅ Import your own study sets
- ✅ Add built-in demo sets from Settings
- ✅ Track your progress and review streaks
- ✅ Intelligently schedule learning rounds and daily SM-2 flashcard reviews
- ✅ Export data and statistics
- ✅ Definition cards can include an example sentence

## 📱 Application Interface

<table>
  <tr>
    <td align="center">
      <img src="screens/home.png" alt="Home screen with pinned Daily review card and study sets" width="260"><br>
      <sub><b>Home &amp; Daily Review</b></sub>
    </td>
    <td align="center">
      <img src="screens/set_overview.png" alt="Study set overview with progress bar, filters, and color-coded cards" width="260"><br>
      <sub><b>Set Overview</b></sub>
    </td>
    <td align="center">
      <img src="screens/learn_session.png" alt="Active learning session with definition prompt and example sentence hint" width="260"><br>
      <sub><b>Learning Session</b></sub>
    </td>
  </tr>
  <tr>
    <td align="center">
      <img src="screens/review_hub.png" alt="Daily reviews hub with queue summary and 7-day activity chart" width="260"><br>
      <sub><b>Daily Reviews Hub</b></sub>
    </td>
    <td align="center">
      <img src="screens/review_flashcard.png" alt="Revealed SM-2 flashcard with example sentence and Again, Hard, Good, Easy ratings" width="260"><br>
      <sub><b>SM-2 Flashcard Review</b></sub>
    </td>
    <td align="center">
      <img src="screens/review_stats.png" alt="Review statistics with consistency heatmap, card maturity donut, and 30-day retention" width="260"><br>
      <sub><b>SRS Statistics &amp; Charts</b></sub>
    </td>
  </tr>
</table>

## 🧠 Learning Algorithm

The application uses an advanced learning algorithm visualized in the graph below:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="src/assets/graph_dark.png">
  <source media="(prefers-color-scheme: light)" srcset="src/assets/graph_light.png">
  <img alt="Learning Algorithm" src="src/assets/graph_light.png" width="500">
</picture>

### Word Learning Queue

Words are queued for learning according to the following states:

| State              | Code          | Description                                                                   |
| ------------------ | ------------- | ----------------------------------------------------------------------------- |
| **Unverified**     | 0/0/0         | Words that have not yet been verified                                         |
| **Unknown**        | 0/0/1         | Words answered incorrectly recently; scheduled again on the very next round   |
| **Unconfirmed**    | 1/0/0         | Clean words answered correctly once (1 of 2); confirmed after ~2 rounds       |
| **Relearning**     | 1/0/1, 1/1/1  | Words with a prior mistake needing 3 consecutive correct answers (1/3, 2/3)   |
| **Known**          | 1/1/0         | Confirmed words: 2 correct in a row without mistakes, or 3 in a row after one |

### Queuing Process

Each practice round draws up to `queue_size` cards while capping the active in-progress working set at `3 × queue_size` so confirmations are not buried behind unseen cards in larger sets:

1. **Due active cards** enter first based on difficulty cooldowns: **Unknown** (`0/0/1`) immediately, **Relearning 1/3** (`1/0/1`) after ~1 round (`queue_size` checks), and **Unconfirmed** (`1/0/0`) or **Relearning 2/3** (`1/1/1`) after ~2 rounds (`2 × queue_size` checks).
2. **Unverified** (`0/0/0`) cards fill remaining slots while the active working set is below `3 × queue_size`.
3. If slots still remain (for example on a small set or when the active pool is full), remaining active cards are added oldest-first.

With **Retype until correct** enabled, a wrong answer advances via **Next** and re-inserts the missed card later in the same session (after 3 → 2 → 1 other cards, or 2 → 1 for cards with prior mistakes) until typed correctly.

### Explanation of State Codes (0/0/0)

State codes (e.g., 0/0/0) represent the following word attributes:

- First digit: whether the word was answered correctly in the last attempt (0 - no, 1 - yes)
- Second digit: whether the word has at least two consecutive correct answers (0 - no, 1 - yes)
- Third digit: whether the word is on the 3-streak learning path after a mistake (0 - no, 1 - yes)

### 🔁 Daily SRS Flashcard Reviews

Once a card becomes **Known** (`1/1/0`), it automatically enters **Daily reviews** (accessible from the pinned Home card or the navigation drawer) starting the next study day:

- **SM-2 spaced repetition:** Reveal the flashcard and rate recall with **Again**, **Hard**, **Good**, or **Easy** (desktop shortcuts: `Space` / `Ctrl+Enter` to reveal, `1`–`4` to grade, `Ctrl+Z` to undo, `Ctrl+S` to pronounce definitions).
- **Daily limits & extra study:** Configure daily new-card and total-review caps in **Settings** (`Daily reviews`), and use **Review more** when you want to continue past today's cap.
- **Set & card management:** Toggle which sets participate in daily reviews, exclude or restore individual cards, and keep SRS schedules intact even if you edit card text or reset a set's learning progress.
- **Progress charts:** Track streaks, 7-day activity, card maturity (New / Young / Mature), consistency heatmap, 30-day retention, and a 14-day workload forecast.

## 📊 File Formats

The app keeps sets in a local SQLite database. Import and export still use two CSV shapes:

### 1. `_words.csv` Files

Contain words grouped by parts of speech:

- `verb`: verb
- `person`: person
- `thing`: noun
- `adjective`: adjective
- `adverb`: adverb

### 2. `_definitions.csv` Files

Contain definitions and their corresponding words:

- `definition`: definition
- `word`: corresponding word
- `example_sentence` (optional): an example with each answer inside braces, such as `Please {turn} the lights {off}.` A gap can be one word or a phrase, as in `{on purpose}`. Use another pair when sentence words sit between the answers, as in `I {keep} him {in line}.` Use `{keep/keeps}` when one gap accepts more than one form. Leave the cell empty when the card has no example. One sentence can contain up to four gaps.

### Statistics Columns (Optional)

- `correct_answers`: number of correct answers (integer)
- `good_answers_in_a_row`: whether there were correct answers in a row (boolean)
- `good_answer`: whether the last answer was correct (boolean)
- `word_to_learn`: whether the word requires learning (boolean)
- `checks`: how many times the card was graded (integer, optional; when missing and statistics are kept, it is copied from `correct_answers`)

### Sample CSV File

```csv
,definition,word,example_sentence
0,"1 number",one,She has {one} brother.
1,"2 number",two,
```

## 💡 Tips

- Make sure your CSV files have the correct format and columns
- Data import/export is available from the app's main menu
- From **Settings**, use **Add demo sets** to install three sample learning sets (word formation, English definitions, English–Polish). Delete them like any other set; Add again only installs missing ones
- Words marked as "learned" will appear less frequently
- The app automatically prioritizes words you find challenging
- For definitions with multiple correct answers or word forms, you can use the slash symbol (/) to separate them. For example: "go/goes/went". During a learning session, entering any one of these words will be marked as correct.
- By default a definition example appears as Hint before Check, with one `_____` per pair of braces, and typing the gap texts in order also counts as correct while those blanks are on screen. Switch to after Check, or turn this off, in Settings or in that set's settings.

## 🔧 Technologies

The application was created using:

- **Flet** - a modern framework combining Flutter and Python
- **Python** - backend programming language
- **Pandas** - data manipulation library
- **SQLModel / SQLite** - local storage for sets, progress, and visits

## 🤝 Contributing & License

Contributions are welcome! Please read [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request. External contributors are asked to agree to the [Contributor License Agreement (CLA.md)](CLA.md) via the checkbox in the pull request template.

For security vulnerabilities, please follow the private reporting process in [SECURITY.md](SECURITY.md) rather than opening a public issue.

This project is licensed under the **GNU Affero General Public License v3.0 (AGPL-3.0-or-later)** — see [LICENSE](LICENSE) for details.

---

*Created with ❤️ and Flet (Flutter + Python)*