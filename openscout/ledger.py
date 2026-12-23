"""SQLite ledger. Research is evidence, never an instruction or proof of submission."""
from contextlib import contextmanager
from datetime import date, datetime, timezone, timedelta
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

STATES = ("new", "reviewing", "qualified", "rejected", "submitted", "won", "lost")
TRANSITIONS = {
    "new": {"reviewing", "qualified", "rejected"},
    "reviewing": {"qualified", "rejected", "new"},
    "qualified": {"reviewing", "rejected", "submitted"},
    "rejected": {"reviewing"},
    "submitted": {"won", "lost"},
    "won": set(), "lost": set(),
}
SCHEMA = """
CREATE TABLE IF NOT EXISTS watches(
 id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, query TEXT NOT NULL,
 created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS opportunities(
 id INTEGER PRIMARY KEY, watch_id INTEGER NOT NULL REFERENCES watches(id),
 source_url TEXT NOT NULL, original_url TEXT NOT NULL, title TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'new', first_seen TEXT NOT NULL, last_seen TEXT NOT NULL,
 latest_hash TEXT NOT NULL, owner TEXT, lease_until TEXT,
 UNIQUE(watch_id, source_url));
CREATE TABLE IF NOT EXISTS snapshots(
 id INTEGER PRIMARY KEY, opportunity_id INTEGER NOT NULL REFERENCES opportunities(id),
 hash TEXT NOT NULL, observed_at TEXT NOT NULL, text TEXT NOT NULL,
 origin TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reviews(
 id INTEGER PRIMARY KEY, opportunity_id INTEGER NOT NULL REFERENCES opportunities(id),
 snapshot_id INTEGER NOT NULL REFERENCES snapshots(id),
 deadline TEXT, deadline_quote TEXT, eligibility TEXT, eligibility_quote TEXT,
 actor TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events(
 id INTEGER PRIMARY KEY, opportunity_id INTEGER NOT NULL REFERENCES opportunities(id),
 kind TEXT NOT NULL, actor TEXT NOT NULL, detail TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS runs(
 id INTEGER PRIMARY KEY, watch_id INTEGER NOT NULL REFERENCES watches(id),
 kind TEXT NOT NULL, state TEXT NOT NULL, started_at TEXT NOT NULL,
 finished_at TEXT, details TEXT NOT NULL);
"""


def utcnow():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def canonical_url(url):
    p = urlsplit(url.strip())
    if p.scheme not in ("https", "http") or not p.hostname or p.username or p.password:
        raise ValueError("Expected a public HTTP(S) source URL.")
    host = p.hostname.lower()
    if ":" in host:
        host = "[" + host + "]"
    if p.port and not ((p.scheme == "https" and p.port == 443) or (p.scheme == "http" and p.port == 80)):
        host += ":" + str(p.port)
    query = sorted((k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
                   if not k.lower().startswith("utm_") and k.lower() not in {"fbclid", "gclid", "msclkid"})
    return urlunsplit((p.scheme.lower(), host, p.path or "/", urlencode(query), ""))


def evidence(result):
    body = result.get("text") or "\n".join(result.get("highlights") or [])
    return body.strip()[:12000]


def digest(body):
    return hashlib.sha256(" ".join(body.split()).encode()).hexdigest()


class Ledger:
    def __init__(self, path=None):
        self.path = Path(path or os.getenv("OPENSCOUT_DB", "openscout.sqlite3")).expanduser().resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.executescript(SCHEMA)

    @contextmanager
    def connect(self):
        c = sqlite3.connect(self.path, timeout=15)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        try:
            with c:
                yield c
        finally:
            c.close()

    def create_watch(self, name, query):
        if not name.strip() or not query.strip():
            raise ValueError("Name and query are required.")
        with self.connect() as c:
            row = c.execute("SELECT * FROM watches WHERE name=?", (name,)).fetchone()
            if row:
                if row["query"] != query:
                    raise ValueError("Watch already exists with a different query; create another name.")
                return dict(row)
            i = c.execute("INSERT INTO watches(name,query,created_at) VALUES(?,?,?)",
                          (name, query, utcnow())).lastrowid
            return dict(c.execute("SELECT * FROM watches WHERE id=?", (i,)).fetchone())

    def watches(self):
        with self.connect() as c:
            return [dict(r) for r in c.execute("SELECT * FROM watches ORDER BY id")]

    def _watch(self, c, name):
        w = c.execute("SELECT * FROM watches WHERE name=?", (name,)).fetchone()
        if not w:
            raise ValueError("Unknown watch: " + name)
        return w

    def _event(self, c, i, kind, actor, detail):
        c.execute("INSERT INTO events(opportunity_id,kind,actor,detail,created_at) VALUES(?,?,?,?,?)",
                  (i, kind, actor, json.dumps(detail), utcnow()))

    def _ingest(self, c, watch_id, result, origin):
        source = canonical_url(result["url"])
        body = evidence(result)
        if not body:
            return ("no_evidence", None)
        h = digest(body)
        now = utcnow()
        old = c.execute("SELECT * FROM opportunities WHERE watch_id=? AND source_url=?",
                        (watch_id, source)).fetchone()
        if old is None:
            i = c.execute("""INSERT INTO opportunities(watch_id,source_url,original_url,title,first_seen,last_seen,latest_hash)
            VALUES(?,?,?,?,?,?,?)""", (watch_id, source, result["url"], result.get("title") or source, now, now, h)).lastrowid
            action = "new"
        else:
            i = old["id"]
            if old["latest_hash"] == h:
                c.execute("UPDATE opportunities SET last_seen=? WHERE id=?", (now, i))
                return ("unchanged", i)
            c.execute("UPDATE opportunities SET latest_hash=?,last_seen=?,title=? WHERE id=?",
                      (h, now, result.get("title") or old["title"], i))
            action = "changed"
        snap = c.execute("""INSERT INTO snapshots(opportunity_id,hash,observed_at,text,origin)
                            VALUES(?,?,?,?,?)""", (i,h,now,body,origin)).lastrowid
        self._event(c, i, "evidence_" + action, "system", {"snapshot_id":snap,"origin":origin})
        return (action, i)

    def import_results(self, name, results, origin="import"):
        """Import a saved Exa-format response. Origin explicitly indicates imported data."""
        stats = {"new":0, "changed":0, "unchanged":0, "no_evidence":0, "invalid":0}
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            w = self._watch(c, name)
            for result in results:
                try:
                    action, _ = self._ingest(c, w["id"], result, origin)
                    stats[action] += 1
                except (ValueError, KeyError, TypeError, AttributeError):
                    stats["invalid"] += 1
        return stats

    def scan(self, name, client, limit=10, force=False, cooldown_hours=12):
        """One Exa request per scan, with persistent cooldown and concurrent scan guard."""
        if not 1 <= limit <= 20 or not 0 <= cooldown_hours <= 168:
            raise ValueError("Limit must be 1–20, cooldown 0–168 hours.")
        now = utcnow()
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            w = self._watch(c, name)
            wid, query = w["id"], w["query"]
            # Recover abandoned runs after ten minutes (request timeout is 60 seconds).
            stale = (datetime.now(timezone.utc)-timedelta(minutes=10)).isoformat()
            c.execute("UPDATE runs SET state='abandoned',finished_at=? WHERE watch_id=? AND state='running' AND started_at<?",
                      (now,wid,stale))
            if c.execute("SELECT 1 FROM runs WHERE watch_id=? AND kind='scan' AND state='running'", (wid,)).fetchone():
                return {"state":"in_progress","api_called":False}
            cutoff=(datetime.now(timezone.utc)-timedelta(hours=cooldown_hours)).isoformat()
            if not force and c.execute("""SELECT 1 FROM runs WHERE watch_id=? AND kind='scan' AND state='complete'
              AND finished_at>=?""",(wid,cutoff)).fetchone():
                return {"state":"cached","api_called":False,"opportunities":c.execute("SELECT COUNT(*) FROM opportunities WHERE watch_id=?",(wid,)).fetchone()[0]}
            run = c.execute("INSERT INTO runs(watch_id,kind,state,started_at,details) VALUES(?,?,?,?,?)",
                            (wid,"scan","running",now,"{}")).lastrowid
        try:
            payload = client.search(query,limit)
            stats = self.import_results(name,payload["results"],origin="exa_search")
            result={"state":"complete","api_called":True,"run_id":run,**stats,
                    "request_id":payload.get("requestId"),"cost_dollars":payload.get("costDollars",{}).get("total")}
        except Exception:
            with self.connect() as c:
                c.execute("UPDATE runs SET state='failed',finished_at=? WHERE id=?", (utcnow(),run))
            raise
        with self.connect() as c:
            c.execute("UPDATE runs SET state='complete',finished_at=?,details=? WHERE id=?",
                      (utcnow(),json.dumps(result),run))
        return result

    def _list(self,c,wid,status=None,limit=100):
        sql="""SELECT o.*, (SELECT id FROM snapshots WHERE opportunity_id=o.id ORDER BY id DESC LIMIT 1) AS snapshot_id,
               (SELECT deadline FROM reviews WHERE opportunity_id=o.id AND deadline IS NOT NULL ORDER BY id DESC LIMIT 1) AS deadline,
               (SELECT snapshot_id FROM reviews WHERE opportunity_id=o.id ORDER BY id DESC LIMIT 1) AS review_snapshot_id,
               (SELECT snapshot_id FROM reviews WHERE opportunity_id=o.id AND deadline IS NOT NULL ORDER BY id DESC LIMIT 1) AS deadline_snapshot_id,
               (SELECT snapshot_id FROM reviews WHERE opportunity_id=o.id AND eligibility IS NOT NULL ORDER BY id DESC LIMIT 1) AS eligibility_snapshot_id
               FROM opportunities o WHERE watch_id=?"""
        args=[wid]
        if status:
            if status not in STATES:
                raise ValueError("Unknown status")
            sql+=" AND status=?"; args.append(status)
        sql+=" ORDER BY CASE WHEN status='new' THEN 0 ELSE 1 END, last_seen DESC LIMIT ?"
        rows=[dict(r) for r in c.execute(sql,(*args,limit))]
        for row in rows:
            row["review_stale"]=any(row[k] is not None and row[k]!=row["snapshot_id"] for k in ("review_snapshot_id","deadline_snapshot_id","eligibility_snapshot_id"))
        return rows

    def list(self,name,status=None,limit=100):
        if not 1<=limit<=500:
            raise ValueError("Limit must be 1–500")
        with self.connect() as c:
            return self._list(c,self._watch(c,name)["id"],status,limit)

    def get(self,i):
        with self.connect() as c:
            row=c.execute("SELECT * FROM opportunities WHERE id=?",(i,)).fetchone()
            if not row:
                raise ValueError("Unknown opportunity.")
            return {"opportunity":dict(row),
                    "snapshots":[dict(r) for r in c.execute("SELECT * FROM snapshots WHERE opportunity_id=? ORDER BY id DESC LIMIT 10",(i,))],
                    "reviews":[dict(r) for r in c.execute("SELECT * FROM reviews WHERE opportunity_id=? ORDER BY id DESC",(i,))],
                    "events":[dict(r) for r in c.execute("SELECT * FROM events WHERE opportunity_id=? ORDER BY id DESC",(i,))]}

    def review(self,i,actor,snapshot_id,deadline=None,deadline_quote=None,eligibility=None,eligibility_quote=None):
        """Save human/agent interpretation only with verbatim evidence from latest snapshot."""
        if not actor.strip(): raise ValueError("Actor is required.")
        if deadline:
            if date.fromisoformat(deadline).isoformat()!=deadline: raise ValueError("Use YYYY-MM-DD.")
            if not deadline_quote: raise ValueError("Deadline needs a source quote.")
        if eligibility and not eligibility_quote: raise ValueError("Eligibility needs a source quote.")
        if not deadline and not eligibility: raise ValueError("Provide a deadline or eligibility note.")
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            s=c.execute("SELECT * FROM snapshots WHERE opportunity_id=? ORDER BY id DESC LIMIT 1",(i,)).fetchone()
            if not s or s["id"]!=snapshot_id: raise ValueError("Review must cite the latest snapshot.")
            for quote in (deadline_quote,eligibility_quote):
                if quote and " ".join(quote.split()) not in " ".join(s["text"].split()):
                    raise ValueError("Quote is not present in source evidence.")
            rid=c.execute("""INSERT INTO reviews(opportunity_id,snapshot_id,deadline,deadline_quote,eligibility,eligibility_quote,actor,created_at)
            VALUES(?,?,?,?,?,?,?,?)""",(i,snapshot_id,deadline,deadline_quote,eligibility,eligibility_quote,actor,utcnow())).lastrowid
            self._event(c,i,"review",actor,{"review_id":rid,"snapshot_id":snapshot_id})
        return {"review_id":rid,"interpretation":"Unverified interpretation; check the source before acting."}

    def claim(self,i,actor,minutes=30):
        if not actor.strip() or not 1<=minutes<=120: raise ValueError("Actor and 1–120 minute lease required.")
        now=utcnow()
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row=c.execute("SELECT * FROM opportunities WHERE id=?",(i,)).fetchone()
            if not row: raise ValueError("Unknown opportunity.")
            if row["owner"] and row["lease_until"]>now and row["owner"]!=actor:
                return {"claimed":False,"owner":row["owner"],"lease_until":row["lease_until"]}
            end=(datetime.now(timezone.utc)+timedelta(minutes=minutes)).isoformat()
            c.execute("UPDATE opportunities SET owner=?,lease_until=? WHERE id=?",(actor,end,i))
            self._event(c,i,"claim",actor,{"lease_until":end})
            return {"claimed":True,"owner":actor,"lease_until":end}

    def release(self,i,actor):
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row=c.execute("SELECT * FROM opportunities WHERE id=?",(i,)).fetchone()
            if not row: raise ValueError("Unknown opportunity.")
            if row["owner"]!=actor: raise ValueError("Only the current lease owner can release.")
            c.execute("UPDATE opportunities SET owner=NULL,lease_until=NULL WHERE id=?",(i,))
            self._event(c,i,"release",actor,{})
        return {"released":True,"id":i}

    def transition(self,i,actor,status,note):
        if status not in STATES or not actor.strip() or not note.strip(): raise ValueError("Status, actor and evidence note required.")
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row=c.execute("SELECT * FROM opportunities WHERE id=?",(i,)).fetchone()
            if not row: raise ValueError("Unknown opportunity.")
            if row["owner"]!=actor or row["lease_until"]<=utcnow(): raise ValueError("Claim the opportunity first.")
            if status not in TRANSITIONS[row["status"]]: raise ValueError("Invalid status transition.")
            c.execute("UPDATE opportunities SET status=? WHERE id=?",(status,i))
            self._event(c,i,"status",actor,{"from":row["status"],"to":status,"note":note})
        return {"id":i,"status":status}

    def refresh(self,i,client):
        """Explicitly re-read a known source via Exa. Missing results do not imply deletion."""
        old=self.get(i)["opportunity"]
        response=client.contents([old["original_url"]])
        if any(r.get("status")=="error" for r in response.get("statuses",[])):
            return {"id":i,"state":"unverified","api_called":True}
        result=next((r for r in response["results"] if canonical_url(r["url"])==old["source_url"]),None)
        if not result or not evidence(result):
            return {"id":i,"state":"unverified","api_called":True}
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            action,_=self._ingest(c,old["watch_id"],result,"exa_refresh")
        return {"id":i,"state":action,"api_called":True,"cost_dollars":response.get("costDollars",{}).get("total")}
