"""Print the SHAPE of notification/circular endpoints - keys, counts, status codes only (public logs)."""
import os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from myupes import MyUPES  # noqa: E402

def shape(v, d=0):
    if isinstance(v, dict):
        return "{" + ", ".join(f"{k}: {shape(x, d+1) if d < 2 else type(x).__name__}" for k, x in list(v.items())[:30]) + "}"
    if isinstance(v, list):
        return f"list[{len(v)}]" + (" of " + shape(v[0], d+1) if v and d < 2 else "")
    return type(v).__name__

p = None
for uid, pw in [(os.environ.get("UPES_SAP_ID", ""), os.environ.get("UPES_PASSWORD", "")),
                (os.environ.get("LMS_USERNAME", ""), os.environ.get("LMS_PASSWORD", ""))]:
    try:
        p = MyUPES(uid, pw); break
    except Exception:
        pass
if not p:
    sys.exit("login failed")
print("has user_id:", bool(p.user_id))
G = "https://myupes-beta.upes.ac.in/apigateway/"
tries = [("GET", f"notification/bell/fetch/slcm/{p.user_id}", None),
         ("GET", "notification/bell/fetch/slcm/", None),
         ("POST", "notification/bell/fetch/slcm/", {"UserId": p.user_id}),
         ("GET", f"notification/bell/fetch/slcm/{p.student_id}", None),
         ("POST", "communication/api/circular/getlist", {"StudentUniqueID": p.student_id}),
         ("POST", "communication/api/circular/getlist", {"StudentId": p.student_id, "PageNumber": 1, "PageSize": 20}),
         ("GET", "communication/api/circular/getlist", None),
         ("POST", "communication/api/circular/getcirculardetailsbystudentid", {"StudentUniqueID": p.student_id})]
for m, path, body in tries:
    try:
        r = p.s.request(m, G + path, json=body, timeout=30)
        try: j = r.json()
        except Exception: j = None
        print(f"{m} {path.replace(p.user_id or 'x', '<uid>').replace(p.student_id, '<sid>')} -> {r.status_code} {shape(j) if j is not None else len(r.content)}")
    except Exception as e:
        print(m, path[:40], "error", type(e).__name__)
r = p.s.post(G + "communication/api/circular/getlist", json={"StudentId": p.student_id, "PageNumber": 1, "PageSize": 20}, timeout=30)
try:
    print("CIRC errors:", {k: [m.replace(p.student_id, '<sid>')[:160] for m in v] for k, v in (r.json().get("errors") or {}).items()})
except Exception as e:
    print("CIRC parse", e)
for m, path, body, params in [
    ("POST", "communication/api/circular/getlist", {"query": {"StudentId": p.student_id}}, None),
    ("POST", "communication/api/circular/getlist", {"query": {"StudentUniqueId": p.student_id, "PageNumber": 1, "PageSize": 20}}, None),
    ("POST", "communication/api/circular/getlist", {"query": {"StudentUniqueID": p.student_id, "PageNo": 1, "PageSize": 20, "SearchText": ""}}, None),
    ("GET", f"notification/bell/fetch/slcm/{p.user_id}/1/20", None, None),
    ("GET", f"notification/bell/fetch/slcm", None, {"userId": p.user_id}),
    ("POST", f"notification/bell/fetch/slcm/{p.user_id}", {}, None),
    ("GET", f"notification/bell/fetch/slcm/{p.user_id}", None, {"pageNumber": 1, "pageSize": 20}),
]:
    try:
        rr = p.s.request(m, G + path, json=body, params=params, timeout=30)
        try: j = rr.json()
        except Exception: j = None
        extra = ""
        if isinstance(j, dict) and j.get("errors"):
            extra = " errs=" + str({k: [x[:100] for x in v] for k, v in j["errors"].items()}).replace(p.student_id, "<sid>")
        print(f"T {m} {path.replace(p.user_id,'<uid>')} {params and list(params)} -> {rr.status_code} {shape(j) if j is not None else len(rr.content)}{extra}")
    except Exception as e:
        print("T error", type(e).__name__)
j = p.s.get(G + f"notification/bell/fetch/slcm/{p.user_id}/1/50", timeout=30).json()
it = (j.get("Item") or {})
ns = it.get("Notifications") or []
print("BELL total:", it.get("TotalNotificationCount"), "page:", len(ns))
if ns:
    print("BELL keys:", {k: type(v).__name__ for k, v in ns[0].items()})
    for k in ("Module", "ModuleName", "Type", "NotificationType", "Category", "Source", "IsRead"):
        if k in ns[0]:
            print("BELL", k, "values:", sorted({str(n.get(k)) for n in ns})[:12])
