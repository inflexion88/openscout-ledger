"""Command-line interface for humans/agents and cron."""
import argparse
import json
import sys
from pathlib import Path
from .ledger import Ledger, STATES
from .exa import ExaClient


def main():
    p=argparse.ArgumentParser(prog="openscout")
    p.add_argument("--db",help="SQLite database path (or OPENSCOUT_DB)")
    sub=p.add_subparsers(dest="cmd",required=True)
    w=sub.add_parser("watch"); w.add_argument("name"); w.add_argument("query")
    sub.add_parser("watches")
    s=sub.add_parser("scan"); s.add_argument("name"); s.add_argument("--limit",type=int,default=10)
    s.add_argument("--force",action="store_true"); s.add_argument("--cooldown-hours",type=int,default=12)
    l=sub.add_parser("list"); l.add_argument("name"); l.add_argument("--status",choices=STATES)
    l.add_argument("--limit",type=int,default=100)
    g=sub.add_parser("get"); g.add_argument("id",type=int)
    i=sub.add_parser("import"); i.add_argument("name"); i.add_argument("file")
    r=sub.add_parser("refresh"); r.add_argument("id",type=int)
    c=sub.add_parser("claim"); c.add_argument("id",type=int); c.add_argument("actor")
    c.add_argument("--minutes",type=int,default=30)
    rel=sub.add_parser("release"); rel.add_argument("id",type=int); rel.add_argument("actor")
    t=sub.add_parser("status"); t.add_argument("id",type=int); t.add_argument("actor"); t.add_argument("status",choices=STATES); t.add_argument("note")
    v=sub.add_parser("review"); v.add_argument("id",type=int); v.add_argument("actor"); v.add_argument("snapshot_id",type=int)
    v.add_argument("--deadline"); v.add_argument("--deadline-quote"); v.add_argument("--eligibility"); v.add_argument("--eligibility-quote")
    a=p.parse_args()
    try:
        db=Ledger(a.db)
        if a.cmd=="watch": data=db.create_watch(a.name,a.query)
        elif a.cmd=="watches": data=db.watches()
        elif a.cmd=="scan": data=db.scan(a.name,ExaClient(),a.limit,a.force,a.cooldown_hours)
        elif a.cmd=="list": data=db.list(a.name,a.status,a.limit)
        elif a.cmd=="get": data=db.get(a.id)
        elif a.cmd=="import":
            obj=json.loads(Path(a.file).read_text())
            data=db.import_results(a.name,obj["results"],origin="imported_response")
        elif a.cmd=="refresh": data=db.refresh(a.id,ExaClient())
        elif a.cmd=="claim": data=db.claim(a.id,a.actor,a.minutes)
        elif a.cmd=="release": data=db.release(a.id,a.actor)
        elif a.cmd=="status": data=db.transition(a.id,a.actor,a.status,a.note)
        elif a.cmd=="review": data=db.review(a.id,a.actor,a.snapshot_id,a.deadline,a.deadline_quote,a.eligibility,a.eligibility_quote)
        print(json.dumps(data,indent=2,ensure_ascii=False))
    except (ValueError,RuntimeError,OSError,KeyError) as exc:
        print("OpenScout: "+str(exc),file=sys.stderr)
        return 1
    return 0

if __name__=="__main__":
    sys.exit(main())
