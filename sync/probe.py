"""Print the SHAPE of attendance responses - keys and distinct status words only, never numbers or names.
The repo is public, so Actions logs are too."""
import datetime as dt, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from myupes import MyUPES  # noqa: E402

p = None
for uid, pw in [(os.environ.get("UPES_SAP_ID", ""), os.environ.get("UPES_PASSWORD", "")),
                (os.environ.get("LMS_USERNAME", ""), os.environ.get("LMS_PASSWORD", ""))]:
    try:
        p = MyUPES(uid, pw); break
    except Exception:
        pass
if not p:
    sys.exit("login failed")
sid = p.student_id
fams = p.post("student-attendance/attendancedropdown", {"StudentUniqueID": sid, "IsAttendance": True}) or []
print("FAMS", len(fams), "keys:", sorted(fams[0].keys()) if fams else None)
terms = (fams[0].get("TermDropdownDetailsList") or []) if fams else []
print("TERMS", len(terms), "keys:", sorted(terms[0].keys()) if terms else None)
print("TERM current flags:", [bool(t.get("IsCurrentTerm")) for t in terms])
term = next((t for t in terms if t.get("IsCurrentTerm")), terms[-1])
mods = term.get("ModuleDropdownDetailsList") or []
print("MODULES", len(mods), "keys:", sorted(mods[0].keys()) if mods else None)
start, end = str(term.get("TermStartDate"))[:10], str(term.get("TermEndDate"))[:10]
r = p.post("student-attendance/studentattendancesummary", {
    "StudentUniqueID": sid, "CourseFamilyId": fams[0].get("CourseFamilyId"), "TermCodeId": term.get("TermCodeId"),
    "CourseList": [{"ID": m.get("ModuleId"), "Name": m.get("ModuleName")} for m in mods],
    "StartDate": start, "EndDate": dt.date.today().isoformat(), "TermStartDate": start, "TermEndDate": end}) or {}
print("SUMMARY keys:", sorted(r.keys()))
for k, v in r.items():
    if k != "AttendanceInfo":
        print("  ", k, "->", type(v).__name__, (sorted(v.keys()) if isinstance(v, dict) else ""))
info = r.get("AttendanceInfo") or []
print("COURSES", len(info))
if info:
    print("COURSE keys:", sorted(info[0].keys()))
    det = info[0].get("AttendanceDetails") or []
    print("DETAIL keys:", sorted(det[0].keys()) if det else None)
    st = set()
    for c in info:
        for d in c.get("AttendanceDetails") or []:
            st.add(str(d.get("AttendanceStatus")))
    print("STATUS words:", sorted(st))
    # which numeric-looking fields exist per course (names only)
    print("NUMERIC course fields:", sorted(k for k, v in info[0].items() if isinstance(v, (int, float))))
d2 = p.post("student-attendance/studentattendancesummary", {"SearchString": "dashboardattendance", "StudentUniqueID": sid}) or {}
print("DASHBOARD keys:", sorted(d2.keys()) if isinstance(d2, dict) else type(d2).__name__)
a = d2.get("AttendanceSummary") if isinstance(d2, dict) else None
print("DASHBOARD AttendanceSummary keys:", sorted(a.keys()) if isinstance(a, dict) else type(a).__name__)
sub, stype, bad, cond_present = set(), set(), 0, 0
for c in info:
    for d in c.get("AttendanceDetails") or []:
        sub.add(str(d.get("AttendanceSubTypeCode"))); stype.add(str(d.get("SessionType")))
        if not str(d.get("SessionDate") or "")[:4].isdigit(): bad += 1
print("SUBTYPE codes:", sorted(sub)); print("SESSION types:", sorted(stype)); print("undated rows:", bad)
S = r.get("AttendanceSummary") or {}
tot = sum(len(c.get("AttendanceDetails") or []) for c in info)
pres = sum(str(d.get("AttendanceStatus")).upper().startswith("PRESENT") for c in info for d in c.get("AttendanceDetails") or [])
print("rows vs portal TotalSessionCount equal:", tot == S.get("TotalSessionCount"), "| present vs TotalAttendance equal:", pres == S.get("TotalAttendance"))
print("portal has condoned:", bool(S.get("TotalCondonedAttendanceCount")))
try:
    mine = pres / tot * 100
    print("my % minus portal %: sign", "+" if mine > float(S.get("TotalPresentPercentage") or 0) + .5 else "-" if mine < float(S.get("TotalPresentPercentage") or 0) - .5 else "0",
          "| portal termwise differs from overall:", S.get("TotalPresentPercentage") != S.get("TotalPresentPercentageTermWise"))
except Exception as e:
    print("cmp error", e)
P = float(S.get("TotalPresentPercentage") or 0); C = S.get("TotalCondonedAttendanceCount") or 0
rows = [d for c in info for d in c.get("AttendanceDetails") or []]
cnd_abs = sum(1 for d in rows if d.get("AttendanceSubTypeCode") == "CNDN-ATTNDNC" and str(d.get("AttendanceStatus")).upper() == "ABSENT")
cnd_all = sum(1 for d in rows if d.get("AttendanceSubTypeCode") == "CNDN-ATTNDNC")
cra_abs = sum(1 for d in rows if d.get("AttendanceSubTypeCode") == "CRA" and str(d.get("AttendanceStatus")).upper() == "ABSENT")
cra_pres = sum(1 for d in rows if d.get("AttendanceSubTypeCode") == "CRA" and str(d.get("AttendanceStatus")).upper() == "PRESENT")
print("condoned rows absent == portal condoned:", cnd_abs == C, "| condoned rows all == portal condoned:", cnd_all == C, "| CRA rows: absent>0", cra_abs > 0, "present>0", cra_pres > 0)
for name, val in [("(P+C)/T", (pres + C) / tot * 100), ("(P+cndabs)/T", (pres + cnd_abs) / tot * 100),
                  ("(P+cnd+cra_abs)/T", (pres + cnd_abs + cra_abs) / tot * 100), ("P/(T-C)", pres / max(1, tot - C) * 100)]:
    print("FORMULA", name, "matches portal (±0.6):", abs(val - P) < 0.6, "| floor match:", int(val) == int(P))
