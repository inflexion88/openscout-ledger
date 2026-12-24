"""Public demo: real ledger operations on fictional inputs, isolated per run."""
import json
import tempfile
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from openscout.ledger import Ledger

def run_demo():
    fixture=json.loads((Path(__file__).resolve().parents[1]/"examples/demo-results.json").read_text())
    steps=[]
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/"demo.sqlite3"
        a=Ledger(path)
        a.create_watch("rfps","Public records and workflow modernization RFPs")
        def capture(title, description, result, ledger):
            rows=ledger.list("rfps")
            steps.append(dict(title=title, description=description, result=result,
                rows=[dict(row, evidence=ledger.get(row["id"])) for row in rows]))
        result=a.import_results("rfps",fixture["results"],"fictional_demo")
        capture("Discover once","Three incoming matches collapse into two unique opportunities.",result,a)
        first=next(r for r in a.list("rfps") if "26-001" in r["source_url"])
        i=first["id"]
        claim=a.claim(i,"agent-a")
        review=a.review(i,"agent-a",first["snapshot_id"],"2027-01-25","Proposals due January 25, 2027.",
             "Requires two relevant references","Eligible firms must have two relevant project references.")
        status=a.transition(i,"agent-a","qualified","Demo only: fictional references are available.")
        capture("Review with evidence","Agent A claims the RFP and records the deadline and eligibility using quotes.",dict(claim=claim,review=review,status=status),a)
        b=Ledger(path)
        result=b.claim(i,"agent-b")
        capture("Prevent duplicate work","Agent B opens the same ledger. Its competing claim is refused.",result,b)
        result=b.import_results("rfps",fixture["results"],"fictional_demo")
        capture("Rescan without clutter","Repeated results update discovery timestamps, but create no duplicates.",result,b)
        changed=dict(fixture["results"][0])
        changed["text"]=changed["text"].replace("January 25","February 1")
        result=b.import_results("rfps",[changed],"fictional_demo")
        capture("Catch changed evidence","A changed deadline creates a source version and flags the previous review as stale.",result,b)
        a.release(i,"agent-a")
        result=b.claim(i,"agent-b")
        capture("Hand off to the next agent","Agent A releases the record; Agent B acquires it with its entire history intact.",result,b)
    return dict(mode="fictional_demo",exa_calls=0,steps=steps)

class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        payload=json.dumps(run_demo()).encode()
        self.send_response(200)
        self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Cache-Control","public, max-age=0, s-maxage=300")
        self.send_header("X-Content-Type-Options","nosniff")
        self.end_headers()
        self.wfile.write(payload)
