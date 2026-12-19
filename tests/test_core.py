import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path

from aconex_procore import match, plan, register
from aconex_procore.procore import Client, ProcoreError
from aconex_procore.rules import DOCUMENT, DRAWING, SKIP, Rules

FIX = Path(__file__).parent / "fixtures"
CFG = json.loads((Path(__file__).parents[1] / "config" / "example.json").read_text())
SITE_A, SITE_B = "Site A", "Site B"


def rows():
    return register.read(FIX / "register.csv")


class RegisterAndRules(unittest.TestCase):
    def test_reads_all_rows_and_keeps_leading_zeros(self):
        r = rows()
        self.assertEqual(len(r), 9)
        self.assertEqual(r[2].rev, "02")          # "02" must not become "2" (the 6 Nov '02_COVER SHEET' fault)

    def test_kinds(self):
        rules = Rules.from_config(CFG)
        k = {x.number: rules.kind(x)[0] for x in rows()}
        self.assertEqual(k["S01-AR-DWG-1001-001"], DRAWING)
        self.assertEqual(k["S01-AR-DWG-1001-001-CAD"], SKIP)       # dwg
        self.assertEqual(k["S01-AR-DWG-0000-001_A"], DOCUMENT)     # contract-set binder
        self.assertEqual(k["S01-AR-DWG-9000-001-REF"], SKIP)       # REF planning set
        self.assertEqual(k["S01-AR-SP-0000-001"], DOCUMENT)

    def test_station(self):
        rules = Rules.from_config(CFG)
        st = {x.number: rules.station(x) for x in rows()}
        self.assertEqual(st["S01-EL-DWG-0000-001"], SITE_A)
        self.assertEqual(st["S02-ME-DWG-8000-001"], SITE_B)

    def test_station_from_title_whole_words_only(self):
        # v1 matched part-words and sent one site's documents to both projects (docs upload, 6 Nov 2026)
        rules = Rules.from_config(CFG)
        mk = lambda n, t: register.Row(n, "1", t, "", "", "", "", "Report", "pdf")
        self.assertEqual(rules.station(mk("Receipt Site B", "Site Area Levy")), SITE_B)      # site named in the number only
        self.assertEqual(rules.station(mk("1 SiteA DD ACCESS", "ACCESS")), SITE_A)            # misspelt
        self.assertEqual(rules.station(mk("Infection Control Management Plan", "x")), "Both stations")


class Matching(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        for n in ["S01-AR-DWG-1001-001 [C].pdf", "S01-AR-DWG-1001-001 [B].pdf", "S01-AR-DWG-1001-001-CAD.dwg",
                  "1234.S01-EL-DWG-0000-001 [02].pdf",           # consultant job prefix
                  "S02-ME-DWG-8000-001 - EQUIPMENT SCHEDULES.pdf",
                  "S02-ST-DWG-0001-001.pdf", "S02-ST-DWG-0001-0010.pdf"]:  # near-miss number
            (d / n).write_bytes(b"%PDF")
        self.files = match.scan(d)
        rules = Rules.from_config(CFG)
        self.dr = [r for r in rows() if rules.kind(r)[0] == DRAWING]

    def tearDown(self):
        self.tmp.cleanup()

    def test_matches(self):
        m = {x.row.number: x for x in match.match_files(self.dr, self.files)}
        self.assertEqual(m["S01-AR-DWG-1001-001"].path.name, "S01-AR-DWG-1001-001 [C].pdf")   # rev picks the right one
        self.assertEqual(m["S01-EL-DWG-0000-001"].path.name, "1234.S01-EL-DWG-0000-001 [02].pdf")
        self.assertEqual(m["S02-ST-DWG-0001-001"].path.name, "S02-ST-DWG-0001-001.pdf")       # not ...-0010
        self.assertEqual(m["S02-HY-DWG-0001-001"].problem, "NO FILE")

    def test_plan(self):
        rules = Rules.from_config(CFG)
        procore = {SITE_A: {"S01-AR-DWG-1001-001": {"id": 1, "rev": "B"}, "S01-EL-DWG-0000-001": {"id": 2, "rev": "02"}},
                   SITE_B: {"S02-ME-DWG-8000-001": {"id": 3, "rev": "C"}, "S02-ST-DWG-0001-001": {"id": 4, "rev": "P3"}}}
        acts = {a.number: a for a in plan.build(match.match_files(self.dr, self.files), rules.station, procore)}
        self.assertEqual(acts["S01-AR-DWG-1001-001"].action, plan.REVISE)
        self.assertEqual(acts["S01-AR-DWG-1001-001"].procore_drawing_id, 1)
        self.assertEqual(acts["S01-EL-DWG-0000-001"].action, plan.SAME)
        self.assertEqual(acts["S02-ME-DWG-8000-001"].action, plan.REVISE)        # C -> 00: scheme change
        self.assertIn("scheme changed", acts["S02-ME-DWG-8000-001"].note)
        self.assertEqual(acts["S02-ST-DWG-0001-001"].action, plan.PROCORE_AHEAD)  # Procore P3, Aconex P2
        self.assertEqual(acts["S02-HY-DWG-0001-001"].action, plan.BLOCKED)      # no file, not in Procore

    def test_partial_download_is_fine_when_procore_is_current(self):
        rules = Rules.from_config(CFG)
        procore = {SITE_B: {"S02-HY-DWG-0001-001": {"id": 5, "rev": "01"}}}
        acts = {a.number: a for a in plan.build(match.match_files(self.dr, self.files), rules.station, procore)}
        self.assertEqual(acts["S02-HY-DWG-0001-001"].action, plan.SAME)


class RevOrder(unittest.TestCase):
    def test_within_scheme(self):
        self.assertLess(plan.rev_order("P1"), plan.rev_order("P10"))
        self.assertLess(plan.rev_order("C"), plan.rev_order("D"))
        self.assertLess(plan.rev_order("Z"), plan.rev_order("AA"))
        self.assertLess(plan.rev_order("09"), plan.rev_order("10"))


class FakeResp(io.BytesIO):
    pass


class ClientRetries(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        h = Path(self.tmp.name)
        (h / "creds.json").write_text(json.dumps({"client_id": "x", "client_secret": "y", "company_id": 1}))
        (h / "token.json").write_text(json.dumps({"access_token": "t", "expires_in": 99999, "obtained": 9e12, "refresh_token": "r"}))
        self.home = h

    def tearDown(self):
        self.tmp.cleanup()

    def _client(self, codes):
        calls = []

        def opener(req, timeout=None):
            calls.append(req)
            code = codes.pop(0)
            if code == 200:
                return FakeResp(b'{"ok": true}')
            raise urllib.error.HTTPError(req.full_url, code, "x", {}, io.BytesIO(b"err"))
        return Client(self.home, opener=opener, sleep=lambda s: None), calls

    def test_retries_429_then_succeeds(self):
        c, calls = self._client([429, 503, 200])
        self.assertEqual(c.call("GET", "/x"), {"ok": True})
        self.assertEqual(len(calls), 3)

    def test_does_not_retry_400(self):
        c, calls = self._client([400])
        with self.assertRaises(ProcoreError):
            c.call("POST", "/x", body={})
        self.assertEqual(len(calls), 1)

    def test_sends_company_header(self):
        c, calls = self._client([200])
        c.call("GET", "/x")
        self.assertEqual(calls[0].get_header("Procore-company-id"), "1")


if __name__ == "__main__":
    unittest.main()
