"""Read-only client for the myUPES (SLCM) student portal.

Uses the same JSON API the official myUPES mobile app talks to:
  1. POST sso/api/account/oauth2/token          -> access token
  2. GET  apigateway/connect-portal/api/studentloginbasicinfo -> student GUID
  3. POST apigateway/<path>                      -> data
This is not an official/public API, so every parser is defensive.
"""
from __future__ import annotations

import datetime as dt
import re

import requests

BASE = "https://myupes-beta.upes.ac.in/"
GATEWAY = BASE + "apigateway/"
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


class PortalError(RuntimeError):
    pass


def clean(name: str) -> str:
    name = re.sub(r"\s+", " ", str(name or "")).strip()
    name = re.sub(r"\s*\((?:theory|lab|practical|tutorial)\)\s*$", "", name, flags=re.I)
    return name.title() if name.isupper() else name


def to24h(s) -> str:
    m = re.search(r"(\d{1,2}):(\d{2})\s*(AM|PM)?", str(s or ""), re.I)
    if not m:
        return str(s or "")[:5]
    h, ap = int(m.group(1)), (m.group(3) or "").upper()
    if ap == "PM" and h != 12:
        h += 12
    if ap == "AM" and h == 12:
        h = 0
    return f"{h:02d}:{m.group(2)}"


def slot_date(v) -> str:
    m = re.search(r"(\d{4})-([A-Za-z]{3})-(\d{1,2})", str(v or ""))
    if m:
        return f"{m.group(1)}-{MONTHS.index(m.group(2).title()) + 1:02d}-{int(m.group(3)):02d}"
    return str(v or "")[:10]


class MyUPES:
    def __init__(self, sap_id: str, password: str, timeout: int = 30):
        self.s = requests.Session()
        self.timeout = timeout
        self.student_id = ""
        self.user_id = ""
        self.email = ""
        self.name = ""
        self.portal_overall = None
        self._login(sap_id.strip().replace(" ", ""), password.strip("\r\n"))

    # ---- auth -------------------------------------------------------------
    def _login(self, sap_id: str, password: str) -> None:
        r = self.s.post(
            BASE + "sso/api/account/oauth2/token",
            json={"UserId": sap_id, "Password": password, "Captcha": "-"},
            headers={"Accept": "application/json", "x-applicationname": "oneportal", "x-requestfrom": "mobile"},
            timeout=self.timeout,
        )
        data = r.json() if r.content else {}
        ident = (data.get("Item") or {}).get("Identity") or {}
        token = ident.get("AccessToken")
        if not r.ok or not token:
            raise PortalError(f"myUPES login failed (HTTP {r.status_code}): {data.get('Message') or 'no token'}")
        self.user_id = str(((data.get("Item") or {}).get("UserInfo") or {}).get("UserId") or "")
        self.s.headers.update({
            "Accept": "application/json",
            "Authorization": f"Bearer {token}",
            "x-applicationname": "connectportal",
            "x-requestfrom": "mobile",
        })
        info = self.get("connect-portal/api/studentloginbasicinfo")
        it = (info.get("Items") or [None])[0] or info.get("Item") or {}
        self.student_id = str(it.get("StudentId") or it.get("GlobalId") or "")
        if not self.student_id:
            raise PortalError("Logged in, but could not read the student ID")
        self.email = it.get("EmailId") or ""
        self.name = " ".join(x for x in [it.get("FirstName"), it.get("LastName")] if x).strip()
        self.s.headers["x-studentUniqueId"] = self.student_id

    def get(self, path: str):
        r = self.s.get(GATEWAY + path, timeout=self.timeout)
        if not r.ok:
            raise PortalError(f"GET {path} -> HTTP {r.status_code}")
        return r.json() if r.content else None

    def post(self, path: str, body: dict):
        r = self.s.post(GATEWAY + path, json=body, timeout=self.timeout)
        if not r.ok:
            raise PortalError(f"POST {path} -> HTTP {r.status_code}")
        return r.json() if r.content else None

    # ---- data -------------------------------------------------------------
    def attendance(self) -> list[dict]:
        """Per-course attendance for the current term: [{name, code, present, total}]."""
        fams = self.post("student-attendance/attendancedropdown",
                         {"StudentUniqueID": self.student_id, "IsAttendance": True}) or []
        fam = fams[0] if fams else {}
        terms = fam.get("TermDropdownDetailsList") or []
        term = next((t for t in terms if t.get("IsCurrentTerm")), terms[-1] if terms else None)
        if not term:
            raise PortalError("No current term found in attendance dropdown")
        start, end = str(term.get("TermStartDate"))[:10], str(term.get("TermEndDate"))[:10]
        r = self.post("student-attendance/studentattendancesummary", {
            "StudentUniqueID": self.student_id,
            "CourseFamilyId": fam.get("CourseFamilyId"),
            "TermCodeId": term.get("TermCodeId"),
            "CourseList": [{"ID": m.get("ModuleId"), "Name": m.get("ModuleName")}
                           for m in term.get("ModuleDropdownDetailsList") or []],
            "StartDate": start, "EndDate": dt.date.today().isoformat(),
            "TermStartDate": start, "TermEndDate": end,
        }) or {}
        # The portal's own formula (verified against its TotalPresentPercentage):
        #   % = present / (sessions - condoned absences)
        # Condoned = absences marked CNDN-ATTNDNC (duty leave, medical, etc.); they don't count against you.
        out = []
        for c in r.get("AttendanceInfo") or []:
            dets = [d for d in c.get("AttendanceDetails") or []
                    if re.match(r"\d{4}-\d{2}-\d{2}", str(d.get("SessionDate") or ""))]
            present = sum(str(d.get("AttendanceStatus") or "").upper().startswith("PRESENT") for d in dets)
            condoned = sum(1 for d in dets if d.get("AttendanceSubTypeCode") == "CNDN-ATTNDNC"
                           and not str(d.get("AttendanceStatus") or "").upper().startswith("PRESENT"))
            out.append({"name": clean(c.get("CourseName")),
                        "code": str(c.get("CohortCode") or c.get("CourseId") or ""),
                        "present": present, "total": len(dets) - condoned, "condoned": condoned})
        summ = r.get("AttendanceSummary") or {}
        try:
            self.portal_overall = float(summ.get("TotalPresentPercentage"))
        except (TypeError, ValueError):
            self.portal_overall = None
        return out

    def timetable(self, monday: dt.date) -> list[dict]:
        """Classes for the week starting `monday`: [{date, start, end, name, code, room, faculty}]."""
        sunday = monday + dt.timedelta(days=6)
        f = lambda d: f"{d.day:02d}-{MONTHS[d.month - 1]}-{d.year}"
        r = self.post("api/timetable", {
            "ActivityCode": "studentdashboard",
            "TimeTableContextDetails": {"SlotStartDate": f(monday), "SlotEndDate": f(sunday),
                                        "StudentCode": self.student_id},
        })
        arr = r if isinstance(r, list) else (r or {}).get("Items") or []
        out = []
        for s in arr:
            mod = (s.get("ModuleList") or [{}])[0]
            fp = s.get("FloorPlanDetails") or {}
            out.append({
                "date": slot_date(s.get("SlotDate")),
                "start": to24h(s.get("SlotStartTime")),
                "end": to24h(s.get("SlotEndTime")),
                "name": clean(mod.get("ModuleName") or "Class"),
                "code": mod.get("ModuleCode") or "",
                "room": fp.get("VenueName") or fp.get("VenueCode") or "",
                "faculty": ((s.get("TeacherList") or [{}])[0]).get("Name") or "",
            })
        return out

    def notifications(self, limit: int = 40) -> list[dict]:
        """Bell notifications, the same list as the bell icon in the myUPES app."""
        if not self.user_id:
            return []
        best: list = []
        # The path ends in two paging numbers; try both orders and keep the fuller page.
        for tail in (f"1/{limit}", f"{limit}/1", f"0/{limit}"):
            try:
                r = self.get(f"notification/bell/fetch/slcm/{self.user_id}/{tail}") or {}
            except PortalError:
                continue
            items = ((r.get("Item") or {}).get("Notifications")) or []
            if len(items) > len(best):
                best = items
        out = []
        for n in best:
            title = re.sub(r"<[^>]+>", " ", str(n.get("NotificationSubject") or "")).strip()
            body = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", str(n.get("NotificationBody") or ""))).strip()
            if title or body:
                out.append({"id": str(n.get("NotificationId") or title + body[:40]), "title": (title or body)[:200],
                            "body": body[:600], "date": str(n.get("RaisedOn") or "")[:19],
                            "read": bool(n.get("IsMarkedAsRead"))})
        return sorted(out, key=lambda x: x["date"], reverse=True)
