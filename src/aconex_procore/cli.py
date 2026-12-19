"""aconex-procore command line.

  aconex-procore register "<ExportDocs.xlsx>" --out reg.csv
  aconex-procore login [--manual]
  aconex-procore whoami   --project config/example.json
  aconex-procore snapshot --project config/example.json --out procore_now.json
  aconex-procore plan     --project config/example.json --register reg.csv --dump "<Aconex dump>" [--snapshot procore_now.json] --out plan.csv
  aconex-procore verify   --project config/example.json --register reg.csv [--snapshot procore_now.json]
  aconex-procore apply    --plan plan.csv --go            (phase 2, see docs/TECHNICAL-DESIGN.md)

plan and verify never write to Procore. Only apply does, and only with --go.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from . import __version__, match, plan, register
from .rules import DRAWING, Rules


def _project(path):
    return json.loads(Path(path).read_text())


def _drawings(cfg, reg_path):
    rules = Rules.from_config(cfg)
    rows = [r for r in register.read(reg_path) if rules.kind(r)[0] == DRAWING]
    return rules, rows


def _procore_now(cfg, snapshot_path):
    if snapshot_path:
        return json.loads(Path(snapshot_path).read_text())
    from .procore import Client
    from .snapshot import drawings
    c = Client()
    return {st: drawings(c, pid, cfg.get("areas", {}).get(st)) for st, pid in cfg["projects"].items()}


def cmd_login(a):
    import http.server, threading, time, urllib.parse, webbrowser
    from .procore import Client, new_state
    c, state, got = Client(), new_state(), {}
    url = c.login_url(state)
    if a.manual:
        print("Open this, sign in, paste the address you land on:\n" + url)
        q = urllib.parse.parse_qs(urllib.parse.urlparse(input("> ").strip()).query)
        if q.get("state", [""])[0] != state:
            sys.exit("State mismatch; start again.")
        got["code"] = q["code"][0]
    else:
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                if q.get("state", [""])[0] == state and "code" in q:
                    got["code"] = q["code"][0]
                self.send_response(200); self.end_headers(); self.wfile.write(b"Signed in. You can close this tab.")
            def log_message(self, *x): pass
        srv = http.server.HTTPServer(("127.0.0.1", 8765), H)
        threading.Thread(target=srv.handle_request, daemon=True).start()
        webbrowser.open(url)
        for _ in range(300):
            if "code" in got: break
            time.sleep(1)
        srv.server_close()
    if "code" not in got:
        sys.exit("No sign-in code received.")
    c.exchange(got["code"]); print("Signed in.")


def cmd_whoami(a):
    from .procore import Client
    c, cfg = Client(), _project(a.project)
    me = c.call("GET", "/rest/v1.0/me"); print("User:", me.get("login"))
    for st, pid in cfg["projects"].items():
        p = c.call("GET", f"/rest/v1.0/projects/{pid}?company_id={c.company_id}"); print(f"{st}: {pid} = {p.get('name')}")


def cmd_snapshot(a):
    now = _procore_now(_project(a.project), None)
    Path(a.out).write_text(json.dumps(now, indent=1))
    print({k: len(v) for k, v in now.items()}, "->", a.out)


def cmd_plan(a):
    cfg = _project(a.project)
    rules, rows = _drawings(cfg, a.register)
    acts = plan.build(match.match_files(rows, match.scan(a.dump)), rules.station, _procore_now(cfg, a.snapshot))
    fields = list(acts[0].as_dict()) if acts else ["station"]
    with open(a.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields); w.writeheader()
        for x in sorted(acts, key=lambda x: (x.station, x.action, x.number)):
            w.writerow(x.as_dict())
    for st, s in plan.summary(acts).items():
        print(st, s)
    print("plan ->", a.out, "(nothing sent to Procore)")
    return 1 if any(x.action == plan.BLOCKED for x in acts) else 0


def cmd_verify(a):
    cfg = _project(a.project)
    rules, rows = _drawings(cfg, a.register)
    now, bad = _procore_now(cfg, a.snapshot), 0
    for r in rows:
        have = now.get(rules.station(r), {}).get(r.number.upper())
        if not have or have["rev"].upper() != r.rev.upper():
            bad += 1
            print(f"MISMATCH {rules.station(r)} {r.number}: Aconex {r.rev}, Procore {have['rev'] if have else 'missing'}")
    print(f"{len(rows) - bad} of {len(rows)} drawings match the Aconex register")
    return 1 if bad else 0


def cmd_register(a):
    rows = register.read(a.xlsx)
    cols = ["File", "Document No", "Title", "Revision", "Status", "Discipline", "Organization", "Date Modified", "Revision Date", "Type"]
    with open(a.out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(cols)
        for r in rows:
            w.writerow([r.file_ext, r.number, r.title, r.rev, r.status, r.discipline, r.issuer,
                        r.extra.get("Date Modified", ""), r.rev_date, r.doc_type])
    print(f"{len(rows)} register rows -> {a.out}")


def cmd_apply(a):
    sys.exit("apply is phase 2 (direct uploads). Until then use v1/procore_push.py. See docs/TECHNICAL-DESIGN.md.")


def main(argv=None):
    p = argparse.ArgumentParser(prog="aconex-procore", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("login"); s.add_argument("--manual", action="store_true"); s.set_defaults(f=cmd_login)
    s = sub.add_parser("whoami"); s.add_argument("--project", required=True); s.set_defaults(f=cmd_whoami)
    s = sub.add_parser("snapshot"); s.add_argument("--project", required=True); s.add_argument("--out", required=True); s.set_defaults(f=cmd_snapshot)
    for name, f in (("plan", cmd_plan), ("verify", cmd_verify)):
        s = sub.add_parser(name); s.add_argument("--project", required=True); s.add_argument("--register", required=True)
        s.add_argument("--snapshot")
        if name == "plan":
            s.add_argument("--dump", required=True); s.add_argument("--out", default="plan.csv")
        s.set_defaults(f=f)
    s = sub.add_parser("register", help="Aconex ExportDocs .xlsx -> register CSV for the v1 scripts")
    s.add_argument("xlsx"); s.add_argument("--out", required=True); s.set_defaults(f=cmd_register)
    s = sub.add_parser("apply"); s.add_argument("--plan"); s.add_argument("--go", action="store_true"); s.set_defaults(f=cmd_apply)
    a = p.parse_args(argv)
    return a.f(a) or 0


if __name__ == "__main__":
    sys.exit(main())
