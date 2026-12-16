"""Hourly sync: myUPES + LMS -> dashboard data (+ Google Calendar, + Telegram).

Env vars (GitHub Actions secrets):
  UPES_SAP_ID, UPES_PASSWORD          required
  LMS_ICAL_URL                        optional, Moodle calendar export link
  GCAL_SERVICE_ACCOUNT, GCAL_CALENDAR_ID   optional, Google Calendar sync
  DASHBOARD_PASSPHRASE                optional, encrypts the site data
  TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID     optional, alerts
  ATTENDANCE_TARGET                   optional, default 75
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import sys
import traceback
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).parent))
import alerts  # noqa: E402
import lms  # noqa: E402
from myupes import MyUPES  # noqa: E402
from seal import seal  # noqa: E402

IST = ZoneInfo("Asia/Kolkata")
ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
STATE = ROOT / "state" / "seen.json"
PALETTE = ["#7dd3fc", "#a78bfa", "#f472b6", "#fbbf24", "#4ade80", "#fb923c", "#60a5fa", "#f87171", "#2dd4bf", "#e879f9"]
env = os.environ.get


def key(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "class"


def words(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{3,}", s.lower()) if w not in {"and", "the", "for", "lab", "with"}}


def match_subject(course: str, subjects: dict) -> str | None:
    if not course:
        return None
    best, score = None, 0
    for k, s in subjects.items():
        sc = len(words(course) & words(s["name"]))
        if s["name"].lower() in course.lower() or (s.get("code") and s["code"].lower() in course.lower()):
            sc += 5
        if sc > score:
            best, score = k, sc
    return best if score >= 2 else None


def attendance_check(subjects: dict, portal) -> dict:
    """Compare our overall % with the portal's own number, so the site can flag a mismatch."""
    a = sum(s["attended"] for s in subjects.values())
    t = sum(s["total"] for s in subjects.values())
    ours = round(a / t * 100, 2) if t else None
    theirs = getattr(portal, "portal_overall", None) if portal else None
    ok = ours is not None and theirs is not None and abs(ours - theirs) < 0.6
    return {"ours": ours, "portal": theirs, "verified": ok}


def main() -> int:
    target = float(env("ATTENDANCE_TARGET") or 75)
    now = dt.datetime.now(IST)
    today = now.date()
    monday = today - dt.timedelta(days=today.weekday())
    errors: list[str] = []

    def shape(uid, pw):
        kind = "email" if "@" in uid else "digits" if uid.isdigit() else "mixed"
        return f"{len(uid)} chars, {kind}; password {len(pw)} chars"

    # myUPES: try the SAP ID login, then the LMS/Outlook login if that fails.
    tries = [(env("UPES_SAP_ID", "").strip(), env("UPES_PASSWORD", "")),
             (env("LMS_USERNAME", "").strip(), env("LMS_PASSWORD", ""))]
    portal = None
    for uid, pw in tries:
        if not uid or not pw:
            continue
        try:
            portal = MyUPES(uid, pw)
            print(f"myUPES login ok with id of {shape(uid, pw)}")
            break
        except Exception as e:
            errors.append(f"myUPES login ({shape(uid, pw)}): {e}")
            print("WARN", errors[-1])

    subjects: dict[str, dict] = {}

    def subject(name: str, code: str = "") -> str:
        k = key(name)
        if k not in subjects:
            subjects[k] = {"name": name, "code": code, "color": PALETTE[len(subjects) % len(PALETTE)],
                           "attended": 0, "total": 0}
        return k

    try:
        if not portal:
            raise RuntimeError("not logged in")
        for c in portal.attendance():
            k = subject(c["name"], c["code"])
            subjects[k].update(attended=c["present"], total=c["total"], condoned=c.get("condoned", 0))
    except Exception as e:  # keep going: a partial dashboard beats none
        errors.append(f"attendance: {e}")

    classes = []
    for wk in (0, 1):
        if not portal:
            break
        try:
            classes += portal.timetable(monday + dt.timedelta(weeks=wk))
        except Exception as e:
            errors.append(f"timetable week {wk}: {e}")
    timetable = []
    for c in classes:
        d = dt.date.fromisoformat(c["date"])
        timetable.append({"date": c["date"], "day": d.isoweekday() % 7, "start": c["start"], "end": c["end"],
                          "sub": subject(c["name"], c["code"]), "room": c["room"], "faculty": c["faculty"]})

    deadlines = []
    try:
        raw = []
        if env("LMS_ICAL_URL"):
            raw = lms.deadlines(env("LMS_ICAL_URL"))
        elif env("LMS_USERNAME") and env("LMS_PASSWORD"):
            raw = lms.deadlines_with_login(env("LMS_USERNAME"), env("LMS_PASSWORD"))
        for d in raw:
            deadlines.append({**d, "sub": match_subject(d["course"] or d["title"], subjects)})
    except Exception as e:
        errors.append(f"lms: {e}")
        print("WARN", errors[-1])

    notices = []
    try:
        notices = portal.notifications() if portal else []
    except Exception as e:
        errors.append(f"notifications: {e}")

    data = {
        "student": {"name": ((portal.name.split() if portal else []) or ["Anhad"])[0]},
        "lastSync": now.isoformat(),
        "target": target,
        "subjects": subjects,
        "attendanceCheck": attendance_check(subjects, portal),
        "timetable": sorted(timetable, key=lambda x: (x["date"], x["start"])),
        "deadlines": [{k: d[k] for k in ("title", "sub", "due", "kind", "url", "course")} for d in deadlines],
        "notices": notices,
        "errors": errors,
    }

    SITE.mkdir(exist_ok=True)
    if env("DASHBOARD_PASSPHRASE"):
        (SITE / "data.enc.json").write_text(json.dumps(seal(data, env("DASHBOARD_PASSPHRASE").strip())))
        import ics
        (SITE / ics.feed_name(env("DASHBOARD_PASSPHRASE").strip())).write_text(ics.build(classes, deadlines))
    else:
        (SITE / "data.json").write_text(json.dumps(data, ensure_ascii=False, indent=1))

    # ---- Google Calendar ------------------------------------------------------
    if env("GCAL_SERVICE_ACCOUNT") and env("GCAL_CALENDAR_ID"):
        try:
            from gcal import GCal
            g = GCal(env("GCAL_SERVICE_ACCOUNT"), env("GCAL_CALENDAR_ID"))
            for c in classes:
                if dt.date.fromisoformat(c["date"]) >= today:
                    g.add_class(c)
            for d in deadlines:
                g.add_deadline(d)
            removed = g.prune(now, now + dt.timedelta(days=13 - today.weekday()))
            print(f"calendar: {len(g.seen)} events synced, {removed} removed")
        except Exception as e:
            errors.append(f"gcal: {e}")
            traceback.print_exc()

    # ---- Phone alerts (ntfy and/or Telegram): new notices, new deadlines, attendance drops, morning brief
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    state.setdefault("deadlines", []); state.setdefault("low", []); state.setdefault("notices", [])
    h = lambda s: hashlib.sha1(s.encode()).hexdigest()[:16]
    first_run = not STATE.exists() or "notices" not in json.loads(STATE.read_text() or "{}")
    new_dl = [d for d in deadlines if h(d["uid"]) not in state["deadlines"]]
    new_nt = [n for n in notices if h(n["id"]) not in state["notices"]]
    low = [k for k, s in subjects.items() if s["total"] and s["attended"] / s["total"] * 100 < target]
    newly_low = [k for k in low if k not in state["low"]]
    site = env("SITE_URL") or "https://anhadsinghshah.github.io/upes-dashboard/"
    msgs = []  # (title, body, tags, priority)
    if not first_run:
        for n in new_nt[:5]:
            msgs.append((f"myUPES: {n['title'][:80]}", n["body"][:300] or n["title"], "bell", 4))
        for d in new_dl[:5]:
            when = dt.datetime.fromisoformat(d["due"]).strftime("%a %d %b, %H:%M")
            msgs.append((f"New on LMS: {d['title'][:70]}", f"Due {when}" + (f" · {d['course']}" if d.get("course") else ""), "memo", 4))
        for k in newly_low:
            s = subjects[k]
            p = target / 100
            need = int(-(-(p * s["total"] - s["attended"]) // (1 - p)))
            msgs.append((f"Attendance alert: {s['name']}", f"{s['attended'] / s['total'] * 100:.1f}%. Attend the next {need} to get back to {target:g}%.", "warning", 4))
    # Morning brief, once a day in the 7 AM (IST) run
    if now.hour == 7 and state.get("brief") != today.isoformat():
        todays = [c for c in classes if c["date"] == today.isoformat()]
        soon = [d for d in deadlines if dt.datetime.fromisoformat(d["due"]).date() <= today + dt.timedelta(days=2)]
        lines = [f"{c['start']} {c['name']}" + (f" ({c['room']})" if c.get("room") else "") for c in todays] or ["No classes today."]
        lines += [f"Due {dt.datetime.fromisoformat(d['due']).strftime('%a %H:%M')}: {d['title']}" for d in soon]
        msgs.append(("Good morning from Chili", "\n".join(lines), "sunny", 3))
        state["brief"] = today.isoformat()
    for title, body, tags, prio in msgs:
        try:
            if env("NTFY_TOPIC"):
                alerts.ntfy(env("NTFY_TOPIC"), title, body, tags, prio, site)
            if env("TELEGRAM_BOT_TOKEN") and env("TELEGRAM_CHAT_ID"):
                alerts.send(env("TELEGRAM_BOT_TOKEN"), env("TELEGRAM_CHAT_ID"), f"{title}\n{body}")
        except Exception as e:
            errors.append(f"alert: {e}")
    if env("NTFY_TOPIC") and env("NTFY_TEST") == "true":
        alerts.ntfy(env("NTFY_TOPIC"), "Chili is connected 🌶️", "You'll get pop-ups here for new myUPES notices, LMS deadlines and attendance alerts.", "tada", 4, site)
    print(f"alerts: {len(msgs)} sent, {len(new_nt)} new notices, {len(new_dl)} new deadlines")
    STATE.parent.mkdir(exist_ok=True)
    state["deadlines"] = sorted({h(d["uid"]) for d in deadlines} | set(state["deadlines"]))[-500:]
    state["notices"] = sorted({h(n["id"]) for n in notices} | set(state["notices"]))[-500:]
    state["low"] = low
    STATE.write_text(json.dumps(state, indent=1))

    print(f"subjects={len(subjects)} classes={len(timetable)} deadlines={len(deadlines)} notices={len(notices)}")
    if not portal and not deadlines:
        print("::error::Could not log in to myUPES or the LMS. Check the login secrets.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
