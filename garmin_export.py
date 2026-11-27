"""Export daily Garmin Connect health data and activities to CSV.

Runs in GitHub Actions. Auth, in order of preference:
  1. Cached tokens in $TOKEN_DIR (kept between runs by actions/cache)
  2. GARMIN_TOKENS secret (token JSON from get_token.py, needed if your account uses MFA)
  3. GARMIN_EMAIL / GARMIN_PASSWORD secrets

Each run re-fetches the last few days (watch syncs can be late) and backfills
any days missing since the last row in data/daily.csv.
"""

import csv
import json
import os
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from garminconnect import Garmin

DATA = Path("data")
RAW = DATA / "raw"
DAILY_CSV = DATA / "daily.csv"
ACT_CSV = DATA / "activities.csv"
TOKEN_DIR = Path(os.environ.get("TOKEN_DIR", ".garmin_tokens"))
REFETCH_DAYS = int(os.environ.get("REFETCH_DAYS", "3"))
BACKFILL_DAYS = int(os.environ.get("BACKFILL_DAYS", "60"))
TZ = os.environ.get("LOCAL_TZ", "Pacific/Auckland")

DAILY_FIELDS = [
    "date",
    "sleep_hours", "deep_hours", "light_hours", "rem_hours", "awake_hours",
    "sleep_score", "sleep_start", "sleep_end",
    "hrv_last_night", "hrv_weekly_avg", "hrv_status", "hrv_baseline_low", "hrv_baseline_high",
    "resting_hr", "avg_stress", "max_stress",
    "body_battery_high", "body_battery_low", "body_battery_charged", "body_battery_drained",
    "body_battery_wake",
    "training_readiness", "training_readiness_level",
    "steps", "total_kcal", "active_kcal", "intensity_min_moderate", "intensity_min_vigorous",
    "avg_respiration", "avg_spo2",
]
ACT_FIELDS = [
    "activity_id", "date", "start_local", "type", "name", "duration_min", "distance_km",
    "avg_hr", "max_hr", "calories", "aerobic_te", "anaerobic_te", "training_load",
]


def g(d, *keys):
    """Safe nested get."""
    for k in keys:
        if not isinstance(d, dict):
            return None
        d = d.get(k)
    return d


def hrs(sec):
    return round(sec / 3600, 2) if isinstance(sec, (int, float)) else None


def ts_local(ms):
    # Garmin's *Local timestamps are local wall-clock time encoded as epoch ms
    if not isinstance(ms, (int, float)):
        return None
    return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%Y-%m-%d %H:%M")


def login():
    TOKEN_DIR.mkdir(parents=True, exist_ok=True)
    token_file = TOKEN_DIR / "garmin_tokens.json"
    secret_tokens = os.environ.get("GARMIN_TOKENS", "").strip()
    if not token_file.exists() and secret_tokens:
        token_file.write_text(secret_tokens)
        print("Seeded token store from GARMIN_TOKENS secret")
    api = Garmin(
        email=os.environ.get("GARMIN_EMAIL") or None,
        password=os.environ.get("GARMIN_PASSWORD") or None,
    )
    api.login(str(TOKEN_DIR))
    # Persist (possibly refreshed) tokens for the next run
    api.client.dump(str(TOKEN_DIR))
    return api


def call(fn, *args):
    try:
        return fn(*args)
    except Exception as e:  # one bad endpoint shouldn't kill the run
        print(f"  warn: {fn.__name__}{args}: {type(e).__name__}: {str(e)[:200]}")
        return None
    finally:
        time.sleep(0.4)


def fetch_day(api, d):
    ds = d.isoformat()
    raw = {
        "summary": call(api.get_user_summary, ds),
        "sleep": call(api.get_sleep_data, ds),
        "hrv": call(api.get_hrv_data, ds),
        "readiness": call(api.get_morning_training_readiness, ds),
    }
    out = RAW / ds[:7]
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{ds}.json").write_text(json.dumps(raw, indent=1, sort_keys=True))

    s, sl, h, r = raw["summary"] or {}, raw["sleep"] or {}, raw["hrv"] or {}, raw["readiness"] or {}
    dsd = g(sl, "dailySleepDTO") or {}
    hs = g(h, "hrvSummary") or {}
    return {
        "date": ds,
        "sleep_hours": hrs(dsd.get("sleepTimeSeconds")),
        "deep_hours": hrs(dsd.get("deepSleepSeconds")),
        "light_hours": hrs(dsd.get("lightSleepSeconds")),
        "rem_hours": hrs(dsd.get("remSleepSeconds")),
        "awake_hours": hrs(dsd.get("awakeSleepSeconds")),
        "sleep_score": g(dsd, "sleepScores", "overall", "value"),
        "sleep_start": ts_local(dsd.get("sleepStartTimestampLocal")),
        "sleep_end": ts_local(dsd.get("sleepEndTimestampLocal")),
        "hrv_last_night": hs.get("lastNightAvg"),
        "hrv_weekly_avg": hs.get("weeklyAvg"),
        "hrv_status": hs.get("status"),
        "hrv_baseline_low": g(hs, "baseline", "balancedLow"),
        "hrv_baseline_high": g(hs, "baseline", "balancedUpper"),
        "resting_hr": s.get("restingHeartRate") or sl.get("restingHeartRate"),
        "avg_stress": s.get("averageStressLevel"),
        "max_stress": s.get("maxStressLevel"),
        "body_battery_high": s.get("bodyBatteryHighestValue"),
        "body_battery_low": s.get("bodyBatteryLowestValue"),
        "body_battery_charged": s.get("bodyBatteryChargedValue"),
        "body_battery_drained": s.get("bodyBatteryDrainedValue"),
        "body_battery_wake": s.get("bodyBatteryAtWakeTime"),
        "training_readiness": r.get("score"),
        "training_readiness_level": r.get("level"),
        "steps": s.get("totalSteps"),
        "total_kcal": s.get("totalKilocalories"),
        "active_kcal": s.get("activeKilocalories"),
        "intensity_min_moderate": s.get("moderateIntensityMinutes"),
        "intensity_min_vigorous": s.get("vigorousIntensityMinutes"),
        "avg_respiration": s.get("avgWakingRespirationValue"),
        "avg_spo2": s.get("averageSpo2"),
    }


def activity_row(a):
    start = a.get("startTimeLocal") or ""
    dur = a.get("duration")
    dist = a.get("distance")
    return {
        "activity_id": a.get("activityId"),
        "date": start[:10],
        "start_local": start[:16],
        "type": g(a, "activityType", "typeKey"),
        "name": a.get("activityName"),
        "duration_min": round(dur / 60, 1) if isinstance(dur, (int, float)) else None,
        "distance_km": round(dist / 1000, 2) if isinstance(dist, (int, float)) and dist else None,
        "avg_hr": a.get("averageHR"),
        "max_hr": a.get("maxHR"),
        "calories": a.get("calories"),
        "aerobic_te": a.get("aerobicTrainingEffect"),
        "anaerobic_te": a.get("anaerobicTrainingEffect"),
        "training_load": round(a["activityTrainingLoad"], 1)
        if isinstance(a.get("activityTrainingLoad"), (int, float)) else None,
    }


def read_csv(path, key):
    if not path.exists():
        return {}
    with path.open(newline="") as f:
        return {row[key]: row for row in csv.DictReader(f)}


def write_csv(path, fields, rows, key):
    rows = sorted(rows.values(), key=lambda r: (str(r.get("date", "")), str(r[key])))
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in fields})


def main():
    DATA.mkdir(exist_ok=True)
    api = login()
    try:
        from zoneinfo import ZoneInfo
        today = datetime.now(ZoneInfo(TZ)).date()
    except Exception:
        today = date.today()

    daily = read_csv(DAILY_CSV, "date")
    if daily:
        last = date.fromisoformat(max(daily))
        start = min(last, today) - timedelta(days=REFETCH_DAYS)
    else:
        start = today - timedelta(days=BACKFILL_DAYS)
    if os.environ.get("START_DATE"):
        start = date.fromisoformat(os.environ["START_DATE"])

    print(f"Fetching {start} .. {today}")
    d = start
    while d <= today:
        print(f"- {d}")
        daily[d.isoformat()] = fetch_day(api, d)
        d += timedelta(days=1)
    write_csv(DAILY_CSV, DAILY_FIELDS, daily, "date")

    acts = read_csv(ACT_CSV, "activity_id")
    new = call(api.get_activities_by_date, start.isoformat(), today.isoformat()) or []
    for a in new:
        row = activity_row(a)
        acts[str(row["activity_id"])] = row
    write_csv(ACT_CSV, ACT_FIELDS, acts, "activity_id")
    print(f"Done: {len(daily)} days, {len(acts)} activities total ({len(new)} in window)")

    api.client.dump(str(TOKEN_DIR))
    filled = sum(1 for k, v in daily.items() if k >= start.isoformat() and v.get("sleep_hours") not in (None, ""))
    if filled == 0 and not new:
        print("No data came back for the whole window; check the login or watch sync.")
        sys.exit(1)


if __name__ == "__main__":
    main()
