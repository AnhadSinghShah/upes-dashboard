"""Write an .ics calendar feed that Google Calendar can subscribe to ("From URL")."""
from __future__ import annotations

import datetime as dt
import hashlib
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
UTC = dt.timezone.utc


def feed_name(passphrase: str) -> str:
    """Unguessable file name derived from your passphrase (the site computes the same)."""
    return "cal-" + hashlib.sha256(("chili-cal:" + passphrase).encode()).hexdigest()[:20] + ".ics"


def _esc(s: str) -> str:
    return (s or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _t(d: dt.datetime) -> str:
    return d.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def build(classes: list[dict], deadlines: list[dict]) -> str:
    now = _t(dt.datetime.now(UTC))
    out = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Chili//UPES//EN", "CALSCALE:GREGORIAN",
           "X-WR-CALNAME:Chili (UPES)", "X-WR-TIMEZONE:Asia/Kolkata", "REFRESH-INTERVAL;VALUE=DURATION:PT1H"]
    for c in classes:
        s = dt.datetime.fromisoformat(f"{c['date']}T{c['start']}").replace(tzinfo=IST)
        e = dt.datetime.fromisoformat(f"{c['date']}T{c['end']}").replace(tzinfo=IST)
        uid = hashlib.sha1(f"class|{c['date']}|{c['start']}|{c['name']}".encode()).hexdigest()
        out += ["BEGIN:VEVENT", f"UID:{uid}@chili", f"DTSTAMP:{now}", f"DTSTART:{_t(s)}", f"DTEND:{_t(e)}",
                f"SUMMARY:{_esc(c['name'])}", f"LOCATION:{_esc(c.get('room', ''))}",
                f"DESCRIPTION:{_esc(c.get('faculty', ''))}",
                "BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:Class", "TRIGGER:-PT10M", "END:VALARM", "END:VEVENT"]
    for d in deadlines:
        due = dt.datetime.fromisoformat(d["due"])
        uid = hashlib.sha1(f"deadline|{d['uid']}".encode()).hexdigest()
        out += ["BEGIN:VEVENT", f"UID:{uid}@chili", f"DTSTAMP:{now}",
                f"DTSTART:{_t(due - dt.timedelta(minutes=30))}", f"DTEND:{_t(due)}",
                f"SUMMARY:{_esc('⚑ ' + d['title'])}", f"DESCRIPTION:{_esc(d.get('course') or '')}",
                "BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:Due tomorrow", "TRIGGER:-P1D", "END:VALARM",
                "BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:Due soon", "TRIGGER:-PT3H", "END:VALARM", "END:VEVENT"]
    out.append("END:VCALENDAR")
    return "\r\n".join(out) + "\r\n"
