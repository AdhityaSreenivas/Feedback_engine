# Feedback Engine

**Turns customer reviews, complaints and staff notes into a list of tasks, with the most urgent one first.**

Upload feedback in bulk, in whatever format you have it. Feedback Engine works out what each entry is about, decides how
urgent it is, sends it to the right team, gives it a due time and tracks it until it is resolved.

![A task opened beside the task list](docs/task.png)

## What it does

| Step | What happens |
|---|---|
| **Add** | Upload many files at once, paste text, or send entries through the API. Columns are recognised, and you can correct them before importing. |
| **Sort** | Each entry is marked as a problem, suggestion, question or praise, and given a subject such as billing, delivery or safety. Anything unclear is kept for a person to look at. |
| **Prioritise** | Problems are Urgent, High, Normal or Low. Every task lists the reasons for its priority, and you can change it. |
| **Group** | Reports of the same problem at the same place become one task. Many reports raise its priority. |
| **Schedule** | Open tasks are spread over working days, most urgent first, within what each team can finish. Work that will miss its due time is pointed out. |
| **Resolve** | Tasks are New, In progress, Waiting, Resolved or Dismissed, with a history. Closing one needs a short note. If the problem is reported again, the task reopens. |

![The schedule](docs/schedule.png)

## What you can upload

Excel (`.xlsx`, `.xls`), CSV and TSV, JSON and JSON lines, Word, PDF, email (`.eml`), web pages, plain text, WhatsApp chat
exports, and ZIP files of any of these. The limit is 50 MB per upload and 200,000 rows per table.

- Importing the same file again adds nothing twice.
- Ratings out of 5, 10 or 100 are put on one scale. Day-first and month-first dates are told apart where the column shows it.
- If a file has a status column, rows that are already closed don't create open tasks.

## Run it

You need Python 3.11 or newer.

```bash
git clone https://github.com/AdhityaSreenivas/Feedback_engine.git
cd Feedback_engine
python3 -m venv .venv && source .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install .
python -m feedback_engine
```

Open <http://localhost:8000>, choose **Add feedback** and try the made-up files in [`sample_data/`](sample_data).

| Setting | Use |
|---|---|
| `APP_PASSWORD` | Password for signing in. Set it on any computer other people can reach. |
| `DATABASE_URL` | A PostgreSQL address. Without it, data is kept in `feedback_engine.sqlite` in the current folder. |
| `HOST`, `PORT` | Where the app listens. The default is `127.0.0.1` and `8000`. |

[`render.yaml`](render.yaml) sets up the app and a database on Render. The app won't start there without a password.

## How priority is decided

Each subject has a starting score out of 100. Wording and context then move it.

| Priority | Score | Default time allowed | Examples |
|---|---|---|---|
| Urgent | 80 and over | 4 hours | Exposed wire, food poisoning, hacked account, harassment |
| High | 55 to 79 | 24 hours | Freezer breakdown, pests, a second complaint about a double charge |
| Normal | 30 to 54 | 3 days | App crash, late delivery, long queue |
| Low | Under 30 | 7 days | Suggestions |

Scores rise when someone could be hurt, a vulnerable person is affected, work has stopped, it was reported before, the
rating is very low, or many people report it. Volume alone never makes a task urgent. "No smell of gas" and "expired
coupon" are recognised as harmless.

Due times, team limits, working days and the time zone can be changed in **Settings**. Subjects, teams and words are in
[`categories.yaml`](feedback_engine/categories.yaml), and safety terms are in [`safety.yaml`](feedback_engine/safety.yaml).

## Send feedback from another system

```bash
curl http://localhost:8000/api/feedback \
  -H "Authorization: Bearer $APP_PASSWORD" -H "Content-Type: application/json" \
  -d '{"text": "Freezer 2 is not working", "location": "Jayanagar", "channel": "Staff app"}'
```

All endpoints are listed at `/docs` while the app is running.

## Limits

- Sorting uses rules and word lists, not a trained model, and its accuracy has not been measured on real feedback. Check
  the "Needs a look" entries, and correct priorities where needed.
- It knows English and common Hinglish best. Hindi, Marathi and Tamil coverage is small, and many of those terms have not
  been checked by a native speaker.
- Scanned PDFs, photos and voice recordings are not read.
- Everyone shares one password. There are no separate accounts or permissions, and names in the history are typed by users.
- There are no email or phone alerts. Overdue tasks show in the app.
- Phone numbers and email addresses are hidden in titles, lists and downloads, but a task shows the original text.

## Develop

```bash
pip install -e ".[dev]"
pytest
ruff check .
```

| File | Job |
|---|---|
| `readers.py` | Reads each file type |
| `mapping.py` | Recognises columns, dates and ratings |
| `classify.py`, `safety.py` | Subject, type, priority and reasons |
| `store.py` | Database, grouping and task changes |
| `schedule.py` | Daily plan |
| `api.py`, `web/` | Server and pages |

IBM Plex Sans is included under the [SIL Open Font License](feedback_engine/web/fonts/OFL-LICENSE.txt).
