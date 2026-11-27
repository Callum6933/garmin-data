# Garmin data export

Free, automatic daily export of my Garmin Connect data to CSV, using GitHub Actions
and the open-source [`garminconnect`](https://github.com/cyberjunky/python-garminconnect) library.

Runs at about 9 AM and 6 PM NZ time. Each run re-fetches the last 3 days (late watch syncs)
and backfills any gap. The first run backfills 60 days.

## Files
- `data/daily.csv`: one row per day: sleep (hours, stages, score), HRV, resting HR, stress,
  body battery, training readiness, steps, calories, intensity minutes.
- `data/activities.csv`: one row per activity (type, duration, HR, training effect, load).
- `data/raw/YYYY-MM/YYYY-MM-DD.json`: full raw responses, in case more fields are wanted later.

## Setup (secrets)
Settings → Secrets and variables → Actions → New repository secret:
- `GARMIN_EMAIL` and `GARMIN_PASSWORD`
- Only if the account has two-step verification: run `python get_token.py` locally and save
  the output as `GARMIN_TOKENS`.

Then Actions → "Garmin daily export" → Run workflow.
To re-fetch history, run it with a start date.
