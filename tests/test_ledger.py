import tempfile
import unittest
from pathlib import Path
from openscout.ledger import Ledger, canonical_url


class FakeExa:
    def __init__(self, rows):
        self.rows=rows
        self.calls=0
    def search(self,q,n):
        self.calls+=1
        return {"results":self.rows[:n],"requestId":"fake","costDollars":{"total":0}}
    def contents(self,urls):
        self.calls+=1
        return {"results":self.rows}


class TestLedger(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=Path(self.temp.name)/"test.db"
        self.a=Ledger(self.path)
        self.a.create_watch("rfp","workflow procurement")
        self.row={"url":"https://example.org/rfp?id=1&utm_source=x","title":"Test proposal",
                  "text":"Proposals due January 25, 2027. Only nonprofits may apply."}
        self.exa=FakeExa([self.row])
    def tearDown(self): self.temp.cleanup()
    def seed(self):
        self.a.import_results("rfp",[self.row])
        return self.a.list("rfp")[0]
    def test_canonical(self):
        self.assertEqual(canonical_url(self.row["url"]),"https://example.org/rfp?id=1")
        self.assertNotEqual(canonical_url(self.row["url"]),canonical_url("https://example.org/rfp?id=2"))
        with self.assertRaises(ValueError): canonical_url("file:///etc/passwd")
    def test_scan_cooldown(self):
        self.assertEqual(self.a.scan("rfp",self.exa)["new"],1)
        self.assertEqual(Ledger(self.path).scan("rfp",self.exa)["state"],"cached")
        self.assertEqual(self.exa.calls,1)
        self.assertEqual(self.a.scan("rfp",self.exa,force=True)["unchanged"],1)
        self.assertEqual(len(self.a.list("rfp")),1)
    def test_claim_and_status(self):
        i=self.seed()["id"]
        self.assertTrue(self.a.claim(i,"a")["claimed"])
        b=Ledger(self.path)
        self.assertFalse(b.claim(i,"b")["claimed"])
        with self.assertRaises(ValueError): b.transition(i,"b","qualified","bad claim")
        self.a.transition(i,"a","qualified","Reviewed the source")
        with self.assertRaises(ValueError): self.a.transition(i,"a","won","No submission")
        self.a.transition(i,"a","submitted","Receipt TEST-001 (fixture)")
        self.assertEqual(b.get(i)["opportunity"]["status"],"submitted")
        with self.assertRaises(ValueError): b.release(i,"b")
        self.a.release(i,"a")
        self.assertTrue(b.claim(i,"b")["claimed"])
        self.assertEqual(b.get(i)["opportunity"]["status"],"submitted")
    def test_review_and_change(self):
        row=self.seed(); i=row["id"]
        with self.assertRaises(ValueError):
            self.a.review(i,"a",row["snapshot_id"],"2027-01-25","fabricated quote")
        self.a.review(i,"a",row["snapshot_id"],"2027-01-25","Proposals due January 25, 2027.")
        self.assertFalse(self.a.list("rfp")[0]["review_stale"])
        self.exa.rows=[dict(self.row,text="Proposals due February 1, 2027.")]
        self.assertEqual(self.a.refresh(i,self.exa)["state"],"changed")
        self.assertTrue(self.a.list("rfp")[0]["review_stale"])
        self.assertEqual(len(self.a.get(i)["snapshots"]),2)
        with self.assertRaises(ValueError):
            self.a.review(i,"a",row["snapshot_id"],"2027-01-25","Proposals due January 25, 2027.")
    def test_watch_independence(self):
        i=self.seed()["id"]
        self.a.create_watch("grants","nonprofit grants")
        self.a.import_results("grants",[self.row])
        self.assertNotEqual(i,self.a.list("grants")[0]["id"])
    def test_gaps(self):
        self.assertEqual(self.a.import_results("rfp",[{"url":"https://example.org/no-evidence"}])["no_evidence"],1)
        i=self.seed()["id"]
        self.exa.rows=[]
        self.assertEqual(self.a.refresh(i,self.exa)["state"],"unverified")
        self.assertEqual(len(self.a.get(i)["snapshots"]),1)
    def test_failed_request(self):
        class Failing:
            def search(self,*a): raise RuntimeError("test failure")
        with self.assertRaises(RuntimeError): self.a.scan("rfp",Failing())
        self.assertEqual(self.a.scan("rfp",self.exa)["new"],1)

if __name__=="__main__": unittest.main()
