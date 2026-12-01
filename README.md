# Training app

My own training app, a Strava alternative. It's personal for now and may become a product later.

- All my workouts in one place: the Strava and Garmin history, new Garmin workouts arriving by themselves,
  weight from Withings.
- Load on one scale for all sports, fitness, fatigue and form, records, and a dashboard that follows my routine.
- Later: progress against my own past, sleep (Withings mat, ResMed machine) and a recovery number each morning.

The plan is in my Obsidian vault: `Personal/Training App/Training App — Plan.md`.

## Rules

- **No real data in this repo, ever.** No Strava or Garmin exports, workout files, ResMed card files or
  Withings data. Tests use made-up files and public sample files only.
- Real data lives only on the copy that runs on my NAS.
- Secrets are typed on the server, never committed.

## Layout (planned)

| Folder    | What                                                    | Session |
|-----------|---------------------------------------------------------|---------|
| `engine/` | The sports maths in plain Python, with no web code      | 1.1     |
| `app/`    | Django, with a typed JSON API (Django Ninja)            | 1.2     |
| `ops/`    | Setup and update scripts for the NAS copy               | 1.2     |
| `web/`    | React front end                                         | 1.5     |

## Status

- Session 1.1 done: the engine reads FIT, GPX and TCX files into second-by-second data. See
  `engine/README.md`.
- Next: session 1.2, the app on the NAS.

## Working on it

```
uv sync                       # creates .venv with the system Python 3.12
.venv/bin/pytest              # tests
.venv/bin/ruff check engine && .venv/bin/mypy
```

uv only accepts packages published at least two weeks before the date in `pyproject.toml`
(`exclude-newer`). Move that date on purpose when updating, and read what changed.
