"""One-off: give older platform audit entries readable names.

Entries written before names were recorded only carry an id ("university #4"). When that record has since been
deleted, the id says nothing, and ids can be reused. This walks the log in order, splits each id's history at the
point the record was (re)created, and takes the name from the deletion entry that closed that span, or from the
live record if it still exists. Only entries without a name are changed. Safe to run more than once.

    python database/backfill_audit_names.py            # dry run
    python database/backfill_audit_names.py --apply
"""
import json
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

DB = Path(__file__).resolve().parent.parent / "acedra.db"
apply = "--apply" in sys.argv

c = sqlite3.connect(DB)
c.row_factory = sqlite3.Row
rows = [dict(r) for r in c.execute("select id, action, resource_type, resource_id, university_id, details from audit_logs order by id")]
for r in rows:
    r["details"] = json.loads(r["details"]) if isinstance(r["details"], str) and r["details"] else (r["details"] or {})

live = {
    "university": {str(i): n for i, n in c.execute("select id, name from universities")},
    "enquiry": {str(i): n for i, n in c.execute("select id, university_name from enquiries")},
    "user": {str(i): n for i, n in c.execute("select id, full_name from users")},
}
uni_by_id = {int(k): v for k, v in live["university"].items()}

# Split each (type, id) history into spans: a span ends at the record's deletion, or just before it is
# created again (an enquiry deleted together with its workspace leaves no deletion entry of its own).
ENDS = {"TENANT_DELETED", "ENQUIRY_DELETED"}
STARTS = {"enquiry": "ENQUIRY_CREATED_BY_STAFF"}
spans = defaultdict(list)  # (type, id) -> [[row, ...], ...]
for r in rows:
    key = (r["resource_type"], r["resource_id"])
    if r["resource_type"] not in live or not r["resource_id"]:
        continue
    sp = spans[key]
    closed = sp and sp[-1][-1]["action"] in ENDS
    restarted = sp and r["action"] == STARTS.get(r["resource_type"]) and any(x["action"] == r["action"] for x in sp[-1])
    if not sp or closed or restarted:
        sp.append([])
    sp[-1].append(r)


def span_name(rtype, rid, span, until):
    for r in span:
        d = r["details"]
        if r["action"] == "TENANT_DELETED" and d.get("name"):
            return d["name"]
        if r["action"] == "ENQUIRY_DELETED" and d.get("university_name"):
            return d["university_name"]
    if rtype == "enquiry":
        # Deleted together with its workspace: that workspace's deletion, before the id was reused, names it.
        for r in rows:
            if span[0]["id"] <= r["id"] < until and r["action"] == "TENANT_DELETED" and r["details"].get("enquiry_deleted"):
                return r["details"].get("name")
    return live[rtype].get(rid) if until == float("inf") else None


changes = []
for (rtype, rid), sp in spans.items():
    for i, span in enumerate(sp):
        until = sp[i + 1][0]["id"] if i + 1 < len(sp) else float("inf")
        name = span_name(rtype, rid, span, until)
        if not name:
            continue
        for r in span:
            d = dict(r["details"])
            d.setdefault("name", name)
            if rtype == "university":
                d.setdefault("university_name", name)
            if d != r["details"]:
                changes.append((r["id"], r["action"], f"{rtype} #{rid}", name, d))
for r in rows:  # entries tied to a university that still exists
    if r["university_id"] in uni_by_id and "university_name" not in r["details"] and not any(ch[0] == r["id"] for ch in changes):
        d = dict(r["details"], university_name=uni_by_id[r["university_id"]])
        changes.append((r["id"], r["action"], "university_id", uni_by_id[r["university_id"]], d))

for cid, action, what, name, _ in changes:
    print(f"#{cid:<5} {action:<28} {what:<16} -> {name}")
print(f"\n{len(changes)} entries {'updated' if apply else 'would be updated (dry run; add --apply)'}")
if apply:
    c.executemany("update audit_logs set details = ? where id = ?", [(json.dumps(d), cid) for cid, _, _, _, d in changes])
    c.commit()
