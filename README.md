# AI Security Engineer Trainee: assignment submission

**Harsh Gupta**, B.Tech ECE, IIIT Bhopal (2023 to 2027)
GitHub: [harshgupta170704](https://github.com/harshgupta170704) · LinkedIn: [harsh-gupta-060771290](https://linkedin.com/in/harsh-gupta-060771290)

All three assignments are in this repo. The code for Assignment 1 runs and is covered by tests (GitHub Actions runs them on every push). Assignments 2 and 3 are written answers. A PDF copy of the full submission is in [`docs/`](docs/).

| Part | Question | Answer |
|---|---|---|
| 1.1 | Fetch books from a REST API, store in SQLite, display | [`assignment-1/books_api/books.py`](assignment-1/books_api/books.py) |
| 1.2 | Fetch student scores from an API, average them, bar chart | [`assignment-1/student_scores/scores.py`](assignment-1/student_scores/scores.py) |
| 1.3 | Import users from a CSV into SQLite | [`assignment-1/csv_import/import_users.py`](assignment-1/csv_import/import_users.py) |
| 1.4 | Most complex Python code I've written | [3D-Tumor-Infiltration-Solver](#14-most-complex-python-code) |
| 1.5 | Most complex database code I've written | [Job-Flow-Automation-Engine, Postgres job queue](#15-most-complex-database-code) |
| 2 | Self rating, LLM chatbot architecture, vector databases | [`assignment-2/README.md`](assignment-2/README.md) |
| 3 | Project I'm proud of and why it's hard | [`assignment-3/README.md`](assignment-3/README.md) |

---

## Assignment 1

### Setup

```bash
git clone https://github.com/harshgupta170704/ai-security-trainee-assignment
cd ai-security-trainee-assignment
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pytest -q                                            # 14 tests
```

Python 3.10 or newer. The only third-party packages are `requests` and `matplotlib` (plus `pytest` for the tests). SQLite comes with Python.

### 1.1 API data to SQLite: books

```bash
cd assignment-1/books_api
python books.py --query "computer security" --limit 15
python books.py --show-only --sort title      # display what is stored, no API call
```

It calls the public [Open Library search API](https://openlibrary.org/dev/docs/api/search) (no key needed), keeps title, author and first publication year, and stores them in `books.db`.

Things I took care of:

- **Re-running is safe.** Each book's Open Library key is `UNIQUE`, and the insert is an `ON CONFLICT ... DO UPDATE`. Running the same search twice refreshes rows instead of duplicating them.
- **Network failures.** Timeouts, connection errors, HTTP 429 and 5xx are retried with exponential backoff (1s, 2s). A 4xx like 404 fails at once, because retrying a bad request won't fix it.
- **Messy API data.** Rows without a key or title are skipped, a missing author becomes `Unknown`, and a year that isn't a sane integer is stored as `NULL`. The table also has a `CHECK` on the year.
- **No SQL injection.** All values go in as bound parameters. The only dynamic SQL is the `ORDER BY`, and that comes from a fixed whitelist, not from user input.

Real output from a run:

```
Fetched 15 books for 'computer security': 15 new, 0 refreshed.

ID | Title                                        | Author                         | Year
----+----------------------------------------------+--------------------------------+------
3  | Computer Security Basics                     | Deborah Russell, Sr. G.T Ga... | 1991
8  | Fundamentals of Computer Security Technology | Edward G. Amoroso              | 1994
2  | Computer security                            | Dieter Gollmann                | 1999
5  | Computer Security                            | Matt Bishop                    | 2002
1  | Computer security                            | William Stallings              | 2007
12 | Computer security and penetration testing    | Alfred Basta                   | 2008
4  | Introduction to computer security            | Michael T. Goodrich            | 2011
7  | Computer Security                            | Wenliang Du                    | 2017
...
15 books stored in books.db
```

### 1.2 Student scores: average and bar chart

```bash
cd assignment-1/student_scores
python scores.py --serve-local                                 # one command, starts the API itself
# or run the API separately and point the script at it:
python mock_api.py --port 8000
python scores.py --url http://127.0.0.1:8000/api/students
```

The problem statement says the data comes from an API but doesn't give one, so [`mock_api.py`](assignment-1/student_scores/mock_api.py) serves [`data/students.json`](assignment-1/student_scores/data/students.json) over HTTP using only the standard library. `scores.py` fetches it with `requests` like any other REST API, so swapping in a real endpoint is just `--url`.

The script works out:

- the **class average** (mean of every valid score: 77.6),
- each student's average, sorted from highest to lowest, and how far each one is from the class average,
- each subject's average.

One decision worth calling out: Reyansh has `null` for Chemistry (absent). Counting that as 0 would drag his average from 85.7 down to 64.2 and push the class average down too, so absent scores are left out and listed in the output. Scores outside 0 to 100, or that aren't numbers, are rejected the same way.

![Average score per student and per subject](assignment-1/student_scores/output/scores_chart.png)

```
Class average: 77.6
Top student: Tara (94.8)
Needs support: Rohan (54.8)
...
Subject averages: Maths 77.0, Physics 74.9, Chemistry 76.7, English 81.8
Left out of the averages:
  - Reyansh / Chemistry: absent
```

### 1.3 CSV to SQLite: users

```bash
cd assignment-1/csv_import
python import_users.py data/users.csv --show
python import_users.py data/users.csv --update-existing   # update names for emails already stored
```

The sample file [`data/users.csv`](assignment-1/csv_import/data/users.csv) is messy on purpose, because real exports are. It has extra spaces, upper-case emails, a duplicate, a broken email, a missing name, a missing email, a name with a comma in quotes, and a name that looks like a SQL injection.

```
Rows read:            14
Inserted:             9
Already in database:  0
Duplicates in file:   1
Rejected:             4
  line 7: invalid email
  line 8: missing name
  line 11: invalid email
  line 14: missing email
Rejected rows written to data/users_rejects.csv
```

How it handles that:

- Headers are matched in any case and order, and a UTF-8 BOM (which Excel adds) is handled.
- Names are trimmed and inner spaces collapsed. Emails are trimmed and lower-cased, and the column is `UNIQUE COLLATE NOCASE`, so `Diya.Patel@` and `diya.patel@` are the same person.
- Bad rows are **not dropped silently**. They go to `users_rejects.csv` with the line number and reason, so someone can fix and re-import them.
- Inserts are batched (`executemany`, 500 rows a batch) inside **one transaction**. If anything fails halfway, nothing is committed, so you never end up with half a file loaded.
- Running it again on the same file inserts 0 rows.
- `Robert'); DROP TABLE users;--` is stored as a plain name. Parameters are bound, never pasted into SQL.

### 1.4 Most complex Python code

**Repo: [github.com/harshgupta170704/3D-Tumor-Infiltration-Solver](https://github.com/harshgupta170704/3D-Tumor-Infiltration-Solver)**

A 3D deep learning model that segments a brain tumor from four MRI sequences (BraTS) and also estimates how the tumor spreads, by forcing the network to obey the Fisher-KPP reaction-diffusion equation, `du/dt = div(D(x) grad u) + rho u (1 - u)`. It is about 7,400 lines of Python across the model, losses, data pipeline and validation.

The files that show the complexity:

- [`losses/physics_loss.py`](https://github.com/harshgupta170704/3D-Tumor-Infiltration-Solver/blob/main/losses/physics_loss.py): the PDE residual written as a differentiable loss on a 3D voxel grid, with tissue-aware diffusion (white matter spreads tumor about 5x faster than grey matter), plus initial-condition, boundary and positivity losses.
- [`data/synthetic_longitudinal.py`](https://github.com/harshgupta170704/3D-Tumor-Infiltration-Solver/blob/main/data/synthetic_longitudinal.py): BraTS has only one scan per patient, so there is no "later" scan to learn growth from. This file is a Fisher-KPP solver (RK4 time stepping, 3D finite-difference kernels) that simulates the future tumor to create training pairs.
- [`models/hybrid_model.py`](https://github.com/harshgupta170704/3D-Tumor-Infiltration-Solver/blob/main/models/hybrid_model.py): a MONAI 3D ResNet encoder with three heads (density, diffusion and proliferation maps, segmentation).
- [`validate_physics.py`](https://github.com/harshgupta170704/3D-Tumor-Infiltration-Solver/blob/main/validate_physics.py): checks that the numerical operators and PDE residual are actually correct before any training, because a wrong Laplacian trains fine and gives garbage.

The hard part was not the network. It was getting a physics loss and a deep learning loss, which are on very different scales, to train together without one swamping the other.

### 1.5 Most complex database code

**Repo: [github.com/harshgupta170704/Job-Flow-Automation-Engine](https://github.com/harshgupta170704/Job-Flow-Automation-Engine)**

A job scheduler where users schedule HTTP jobs and several .NET worker processes run them. PostgreSQL is the queue, so the hard problems are all database problems: many workers polling the same table at once, without two of them running the same job, and without losing a job when a worker dies.

- [`JobQueue.cs`](https://github.com/harshgupta170704/Job-Flow-Automation-Engine/blob/main/backend/JobPlatform.Infrastructure/Services/JobQueue.cs): dequeue is `SELECT ... WHERE Status = 'Pending' AND ScheduledAt <= now() ORDER BY ScheduledAt LIMIT 1 FOR UPDATE SKIP LOCKED` inside a transaction. `SKIP LOCKED` lets each worker grab a different row without blocking on the others, so there's no double execution and no lock queue.
- [`StaleJobRecovery.cs`](https://github.com/harshgupta170704/Job-Flow-Automation-Engine/blob/main/backend/JobPlatform.Worker/Services/StaleJobRecovery.cs): workers write a heartbeat. A background service finds executions stuck in `Running` with an old heartbeat (the worker crashed) and puts them back in the queue.
- [`JobQueueProcessor.cs`](https://github.com/harshgupta170704/Job-Flow-Automation-Engine/blob/main/backend/JobPlatform.Worker/Services/JobQueueProcessor.cs): failed attempts are re-queued with exponential backoff, capped at 300 seconds.
- [`AppDbContext.cs`](https://github.com/harshgupta170704/Job-Flow-Automation-Engine/blob/main/backend/JobPlatform.Infrastructure/Data/AppDbContext.cs): the indexes are built for the queries the workers actually run: a composite `(Status, ScheduledAt)` index for the dequeue, `(IsActive, NextRunAt)` for the scheduler, `(JobId, CreatedAt DESC)` for the history page, and a **partial** index on `IdempotencyKey` that ignores cancelled runs.

---

## Repo layout

```
assignment-1/
  books_api/         books.py
  student_scores/    scores.py, mock_api.py, data/students.json, output/scores_chart.png
  csv_import/        import_users.py, data/users.csv
assignment-2/        README.md   (written answers)
assignment-3/        README.md   (written answer)
tests/               14 pytest tests for assignment 1
docs/                PDF of the whole submission
.github/workflows/   CI: tests + runs every script
```
