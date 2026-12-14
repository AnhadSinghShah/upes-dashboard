# Jarvis: my UPES dashboard

A personal dashboard for UPES that's better than the portal:

- **Today**: classes, rooms and the free gaps in between
- **Attendance planner**: per subject, "you can skip N" or "attend the next N to get back to 75%"
- **Deadlines** from the LMS (Moodle) with countdowns
- **Google Calendar**: classes (10 min reminder) and deadlines (1 day + 3 h reminders)
- **Telegram alerts** for new deadlines and subjects dropping below your target
- Switchable sceneries (dawn, day, sunset, night, rain, sakura) that follow the time of day

An hourly GitHub Action pulls your data, encrypts it with your passphrase and
publishes the site to GitHub Pages. Nothing personal is committed to the repo.

## Setup (about 15 minutes, once)

Add these in **Settings → Secrets and variables → Actions → New repository secret**:

| Secret | What it is |
|---|---|
| `UPES_SAP_ID` | your SAP ID / myUPES user ID |
| `UPES_PASSWORD` | your myUPES password |
| `DASHBOARD_PASSPHRASE` | any passphrase you choose; the site asks for it once per device |
| `LMS_ICAL_URL` | LMS deadlines (see below) |
| `GCAL_SERVICE_ACCOUNT` | Google service account JSON key (see below) |
| `GCAL_CALENDAR_ID` | the Gmail address of the Google account to put events in |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | optional alerts |

Optional variable: `ATTENDANCE_TARGET` (default `75`).

### LMS deadlines
On [lms.upes.ac.in](https://lms.upes.ac.in): **Calendar → Import or export calendars → Export calendar**,
choose *All events* and *Recent and next 60 days*, click **Get calendar URL** and paste that
URL into `LMS_ICAL_URL`. It's Moodle's own private feed link; treat it like a password.

### Google Calendar
1. Go to [console.cloud.google.com](https://console.cloud.google.com), create a project, and enable the **Google Calendar API**.
2. **IAM & Admin → Service accounts → Create**. Open it, **Keys → Add key → JSON**. Paste the whole file into `GCAL_SERVICE_ACCOUNT`.
3. In Google Calendar (on the account you want), **Settings → your calendar → Share with specific people**,
   add the service account's email with **Make changes to events**.
4. Put that calendar's ID (usually your Gmail address) into `GCAL_CALENDAR_ID`.

### Telegram (optional)
Talk to [@BotFather](https://t.me/BotFather) → `/newbot` → copy the token. Message your bot once, then open
`https://api.telegram.org/bot<TOKEN>/getUpdates` to find your chat id.

### Publish the site
**Settings → Pages → Source: GitHub Actions.** Pages on a private repo needs GitHub Pro, which is
free with the [GitHub Student Developer Pack](https://education.github.com/pack). Then
**Actions → Sync Jarvis → Run workflow**. Your site appears at `https://<you>.github.io/upes-dashboard/`.

## How it reads your data
myUPES has no public API. `sync/myupes.py` uses the same JSON endpoints the official
myUPES app uses, read-only, with your own login. If UPES changes them, the sync logs a
warning and the dashboard keeps the last good parts. Endpoint notes came from the
open-source [Shreyansh779/today](https://github.com/Shreyansh779/today) client.

## Run locally
```bash
pip install -r requirements.txt
UPES_SAP_ID=... UPES_PASSWORD=... python sync/main.py   # writes site/data.json
cd site && python -m http.server 8000                    # open http://localhost:8000
```
Opening `site/index.html` with no data shows demo data.
