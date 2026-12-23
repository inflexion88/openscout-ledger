"""Offline reproducible handoff: no API key and no live outreach."""
import json
import tempfile
from pathlib import Path
from openscout.ledger import Ledger

fixture=json.loads((Path(__file__).parent/"demo-results.json").read_text())
with tempfile.TemporaryDirectory() as temp:
    path=Path(temp)/"demo.sqlite3"
    a=Ledger(path)
    a.create_watch("rfps","Public records and workflow modernization RFPs")
    print("First discovery:",a.import_results("rfps",fixture["results"],"fictional_demo"))
    first=next(r for r in a.list("rfps") if "26-001" in r["source_url"])
    i=first["id"]
    print("Agent A:",a.claim(i,"agent-a"))
    a.review(i,"agent-a",first["snapshot_id"],"2027-01-25","Proposals due January 25, 2027.",
             "Requires two relevant references","Eligible firms must have two relevant project references.")
    a.transition(i,"agent-a","qualified","Demo only: fictional references are available.")
    b=Ledger(path)
    print("Agent B duplicate prevention:",b.claim(i,"agent-b"))
    print("Repeated discovery:",b.import_results("rfps",fixture["results"],"fictional_demo"))
    changed=dict(fixture["results"][0])
    changed["text"]=changed["text"].replace("January 25","February 1")
    print("Changed source:",b.import_results("rfps",[changed],"fictional_demo"))
    result=next(r for r in b.list("rfps") if r["id"]==i)
    print("Handoff status:",result["status"],"| stale review:",result["review_stale"])
    print("History:",len(b.get(i)["snapshots"]),"source versions")
