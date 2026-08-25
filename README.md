# Canvas → Google Calendar sync

Two scripts:
- `sync_assignments.py` — pulls every assignment/quiz/discussion due date from Canvas's Planner API and pushes it to Google Calendar. Safe to re-run — dedupes and updates in place.
- `add_class_schedule.py` — creates your recurring lecture/lab meeting times as one recurring event per class, read from `schedule.yaml`. Canvas doesn't reliably expose official meeting times via API, so this is config-driven — fill it in once per semester from your registration record.

## 1. Install dependencies

```bash
cd canvas_gcal_sync
pip install -r requirements.txt --break-system-packages
```

## 2. Get a Canvas access token

1. Log into Canvas → **Account** → **Settings**
2. Scroll to **Approved Integrations** → **+ New Access Token**
3. Purpose: `gcal-sync`, no expiration date needed → **Generate Token**
4. Copy it immediately — Canvas only shows it once.

## 3. Set up Google Calendar API access (one-time, ~5 min)

1. Go to https://console.cloud.google.com/ → create a new project (any name, e.g. `canvas-sync`)
2. **APIs & Services → Library** → search "Google Calendar API" → **Enable**
3. **APIs & Services → OAuth consent screen** → User type: **External** → fill app name/email → **Save and Continue** through the rest → on the **Test users** step, add your own Google account email
4. **APIs & Services → Credentials** → **+ Create Credentials → OAuth client ID** → Application type: **Desktop app** → name it anything → **Create**
5. Download the JSON → rename it `credentials.json` → put it in this folder

## 4. Configure

```bash
cp config.example.yaml config.yaml
cp schedule.example.yaml schedule.yaml
```

Edit `config.yaml`: paste your Canvas domain and token.
Edit `schedule.yaml`: fill in your actual classes, days, times, and semester start/end dates.

## 5. First run (opens a browser once for Google consent)

```bash
python sync_assignments.py
python add_class_schedule.py
```

A browser tab opens asking you to approve access — approve it. After that, `token.json` is cached and every future run is silent.

## 6. Automate it (push-like sync)

**macOS/Linux — cron, every 15 minutes:**
```bash
crontab -e
```
add:
```
*/15 * * * * cd /full/path/to/canvas_gcal_sync && /usr/bin/python3 sync_assignments.py >> sync.log 2>&1
```

**Windows — Task Scheduler:**
```
schtasks /create /tn "CanvasSync" /tr "python C:\full\path\to\canvas_gcal_sync\sync_assignments.py" /sc minute /mo 15
```

`add_class_schedule.py` only needs to run once per semester (or whenever `schedule.yaml` changes) — no need to cron it.

## Notes

- **Rename the tag, not the code**: if you switch calendars, just change `calendar_id` in `config.yaml`.
- **Dedup logic**: every event carries a hidden `extendedProperties.private` tag (Canvas plannable ID, or a slug for classes). Re-running never creates duplicates — it checks for the tag first.
- **What counts as "everything"**: `planner/items` covers assignments, quizzes, and graded discussions with due dates — the same set that shows in your Canvas "To Do" list. It does not include announcements or ungraded pages.
- **Time zone**: class schedule events are pinned to `America/Chicago`. Change it in `add_class_schedule.py` if that's wrong for you.
