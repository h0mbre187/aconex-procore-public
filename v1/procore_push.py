#!/usr/bin/env python3
"""procore_push.py - upload a procore_prep.py output folder to Procore Drawings. Standard library only.

Setup (once): %USERPROFILE%\\.procore\\creds.json
  {"client_id": "...", "client_secret": "...", "company_id": 123,
   "projects": {"Site A": 111, "Site B": 222},
   "areas": {"Site A": 333, "Site B": 444}}     (Drawing Areas are on in both projects)
Redirect URI on the app: http://127.0.0.1:8765/callback

Commands
  python procore_push.py login [--manual]      browser sign-in once; refresh token kept in token.json
  python procore_push.py whoami                your user, the company, and the two projects
  python procore_push.py sets  <station>       list drawing sets in that project
  python procore_push.py push  "<upload folder>" --date 29.10.26 [--set-prefix TX] [--set-suffix "IFC"] [--only "Site A/03. Electrical"] [--limit 1] [--go]

push reads <folder>/<station>/<NN. Discipline>/*.pdf, finds or creates set "<prefix> <date> | <Discipline>" in the station's project,
uploads the PDFs (received date = --date, read number and rev from filename, rev after first underscore), polls until Procore
reports ready_for_review, and writes _procore_push_log.csv in the folder. Without --go it only prints what it would do.
Review / Confirm all / Publish stay manual in Procore (no API for them).

  python procore_push.py docs "<documents folder>" [--root "Aconex - Consultant documents"] [--only "<station>"] [--go]
docs uploads a documents folder (<station or Both stations>/<Type>/files) to Procore Documents under one root folder,
one folder per Type. In Specifications, tender 'Contract Set' copies and older issues go to a '_Tender and superseded issues'
subfolder; the newest current issue per discipline stays on top. 'Both stations' goes to both projects. Existing files are skipped.
"""
import json, os, sys, time, uuid, csv, base64, hashlib, secrets, urllib.parse, urllib.request, urllib.error, webbrowser, http.server, threading, datetime

HOME = os.path.join(os.path.expanduser("~"), ".procore")
CREDS = os.path.join(HOME, "creds.json"); TOKEN = os.path.join(HOME, "token.json")
AUTH = "https://login.procore.com/oauth/authorize"; TOK = "https://login.procore.com/oauth/token"
API = "https://api.procore.com"; REDIRECT = "http://127.0.0.1:8765/callback"

def creds(): return json.load(open(CREDS))

def _post_form(url, data):
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(), method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    return json.load(urllib.request.urlopen(req))

def save_token(t):
    t["obtained"] = time.time(); json.dump(t, open(TOKEN, "w"))

def login(manual=False):
    c = creds(); state = secrets.token_urlsafe(16)
    url = AUTH + "?" + urllib.parse.urlencode({"response_type": "code", "client_id": c["client_id"], "redirect_uri": REDIRECT, "state": state})
    code = {}
    if manual:
        print("Open this URL, sign in, then paste the full address you land on:\n" + url)
        back = input("> ").strip(); q = urllib.parse.parse_qs(urllib.parse.urlparse(back).query); code["c"] = q["code"][0]
    else:
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                if q.get("state", [""])[0] == state and "code" in q: code["c"] = q["code"][0]
                self.send_response(200); self.end_headers(); self.wfile.write(b"Procore sign-in done. You can close this tab.")
            def log_message(self, *a): pass
        srv = http.server.HTTPServer(("127.0.0.1", 8765), H)
        threading.Thread(target=srv.handle_request, daemon=True).start()
        webbrowser.open(url); print("Browser opened for Procore sign-in...")
        for _ in range(300):
            if "c" in code: break
            time.sleep(1)
        srv.server_close()
    if "c" not in code: sys.exit("No code received.")
    t = _post_form(TOK, {"grant_type": "authorization_code", "code": code["c"], "client_id": c["client_id"],
                         "client_secret": c["client_secret"], "redirect_uri": REDIRECT})
    save_token(t); print("Signed in. Token saved to", TOKEN)

def token():
    if not os.path.exists(TOKEN): sys.exit("Run: python procore_push.py login")
    t = json.load(open(TOKEN))
    if time.time() - t.get("obtained", 0) > t.get("expires_in", 5400) - 300:
        c = creds()
        t = _post_form(TOK, {"grant_type": "refresh_token", "refresh_token": t["refresh_token"], "client_id": c["client_id"], "client_secret": c["client_secret"]})
        save_token(t)
    return t["access_token"]

def call(method, path, body=None, ctype=None, raw=None, soft=False):
    c = creds(); h = {"Authorization": "Bearer " + token(), "Procore-Company-Id": str(c["company_id"])}
    data = None
    if body is not None: data = json.dumps(body).encode(); h["Content-Type"] = "application/json"
    if raw is not None: data = raw; h["Content-Type"] = ctype
    req = urllib.request.Request(API + path, data=data, method=method, headers=h)
    try:
        r = urllib.request.urlopen(req, timeout=600); txt = r.read()
        return json.loads(txt) if txt else {}
    except urllib.error.HTTPError as e:
        msg = e.read().decode(errors="replace")[:800]
        if soft: return {"_error": e.code, "_msg": msg}
        if e.code == 403: msg += "\n403: the app may need installing by a company admin (App Management), or your role lacks this tool."
        sys.exit(f"{method} {path} -> HTTP {e.code}\n{msg}")

def whoami():
    c = creds(); me = call("GET", "/rest/v1.0/me"); print("User:", me.get("login"), me.get("name", ""))
    for st, pid in c["projects"].items():
        p = call("GET", f"/rest/v1.0/projects/{pid}?company_id={c['company_id']}"); print(f"{st}: {pid} = {p.get('name')}")

def list_sets(pid):
    return call("GET", f"/rest/v1.0/projects/{pid}/drawing_sets")

def find_or_create_set(pid, name, date_iso, go):
    for s in list_sets(pid):
        if s.get("name") == name: return s["id"], False
    if not go: return None, True
    path = f"/rest/v1.0/projects/{pid}/drawing_sets"
    tries = [{"name": name, "date": date_iso}, {"drawing_set": {"name": name, "date": date_iso}}, {"name": name}]
    for body in tries:
        s = call("POST", path, body, soft=True)
        if "_error" not in s: return s["id"], True
    # last resort: form-encoded
    s = call("POST", path, raw=urllib.parse.urlencode({"name": name, "date": date_iso}).encode(), ctype="application/x-www-form-urlencoded", soft=True)
    if "_error" in s: sys.exit(f"Could not create drawing set '{name}': HTTP {s['_error']} {s['_msg']}")
    return s["id"], True

def multipart(fields, files):
    b = "----procore" + uuid.uuid4().hex; out = []
    for k, v in fields.items():
        out += [f"--{b}\r\n".encode(), f'Content-Disposition: form-data; name="{k}"\r\n\r\n'.encode(), str(v).encode(), b"\r\n"]
    for p in files:
        fn = os.path.basename(p).replace('"', "'")
        out += [f"--{b}\r\n".encode(), f'Content-Disposition: form-data; name="files[]"; filename="{fn}"\r\nContent-Type: application/pdf\r\n\r\n'.encode(),
                open(p, "rb").read(), b"\r\n"]
    out.append(f"--{b}--\r\n".encode()); return b"".join(out), "multipart/form-data; boundary=" + b

def _s3_upload(pid, path):
    fn = os.path.basename(path)
    up = call("POST", f"/rest/v1.0/projects/{pid}/uploads", {"response_filename": fn, "response_content_type": "application/pdf"})
    b = "----s3" + uuid.uuid4().hex; out = []
    for k, v in up["fields"].items():
        out += [f"--{b}\r\n".encode(), f'Content-Disposition: form-data; name="{k}"\r\n\r\n'.encode(), str(v).encode(), b"\r\n"]
    out += [f"--{b}\r\n".encode(), f'Content-Disposition: form-data; name="file"; filename="{fn}"\r\nContent-Type: application/pdf\r\n\r\n'.encode(),
            open(path, "rb").read(), b"\r\n", f"--{b}--\r\n".encode()]
    urllib.request.urlopen(urllib.request.Request(up["url"], data=b"".join(out), method="POST",
                           headers={"Content-Type": "multipart/form-data; boundary=" + b}), timeout=600).read()
    return up["uuid"]

_DRAWINGS = {}
def direct_upload(pid, area, sid, iso, pdfs):
    """Filename NUMBER_REV_TITLE.pdf -> drawing upload with explicit revision (and number/title for new drawings).
    Drawing date is set to the transmittal date (Procore requires one for a revision)."""
    if area not in _DRAWINGS:
        _DRAWINGS[area] = {d["number"]: d for d in call("GET", f"/rest/v1.1/drawing_areas/{area}/drawings?project_id={pid}")}
    imports = []
    for path in pdfs:
        num, rev, title = [x.strip() for x in os.path.splitext(os.path.basename(path))[0].split("_", 2)]
        imp = {"upload_uuid": _s3_upload(pid, path), "default_revision": rev, "received_date": iso, "drawing_date": iso}
        d = _DRAWINGS[area].get(num)
        if d: imp["drawing_id"] = d["id"]
        else: imp.update({"drawing_number": num, "title": title})
        imports.append(imp)
    return call("POST", f"/rest/v1.1/projects/{pid}/drawing_uploads",
                {"drawing_upload": {"drawing_area_id": area, "drawing_set_id": sid, "drawing_log_imports": imports}})

def push(folder, date, prefix="TX", only=None, limit=None, go=False, into_existing=False, suffix=""):
    c = creds(); d = datetime.datetime.strptime(date, "%d.%m.%y").date(); iso = d.isoformat()
    log = []; plan = []
    for st in sorted(os.listdir(folder)):
        sp = os.path.join(folder, st)
        if not os.path.isdir(sp) or st not in c["projects"]: continue
        for disc in sorted(os.listdir(sp)):
            dp = os.path.join(sp, disc)
            if not os.path.isdir(dp) or disc.startswith("_"): continue
            if only and f"{st}/{disc}" != only: continue
            pdfs = sorted(os.path.join(dp, f) for f in os.listdir(dp) if f.lower().endswith(".pdf"))
            if limit: pdfs = pdfs[:limit]
            label = disc.split(". ", 1)[-1] if disc[:2].isdigit() else disc.title()
            plan.append((st, c["projects"][st], f"{prefix} {date} | {label}{(" " + suffix) if suffix else ""}", pdfs))
    areas = c.get("areas", {})
    for st, pid, name, pdfs in plan:
        sid, new = find_or_create_set(pid, name, iso, go)
        print(f"{st} | set '{name}' {'(new)' if new else '(exists)'} | {len(pdfs)} PDFs")
        if not new and not into_existing:
            print("   skipped: set already exists (use --into-existing to add to it)"); continue
        if not go: continue
        for i in range(0, len(pdfs), 10):  # 10 files per request keeps each POST small
            chunk = pdfs[i:i + 10]
            # 04.12.26: send number / revision / title explicitly. Procore's own filename parsing missed number revs
            # ("_1_") and put them in the title, then guessed the next letter as the revision.
            up = direct_upload(pid, areas[st], sid, iso, chunk)
            uid = up.get("id"); status = up.get("status")
            polls = [f"/rest/v1.0/projects/{pid}/drawing_uploads/{uid}", f"/rest/v1.0/drawing_uploads/{uid}?project_id={pid}",
                     f"/rest/v1.1/projects/{pid}/drawing_uploads/{uid}"]
            good = None
            for _ in range(60):
                if status in ("ready_for_review", "reviewed", "failed"): break
                time.sleep(10)
                for pth in ([good] if good else polls):
                    r = call("GET", pth, soft=True)
                    if "_error" not in r: good = pth; status = r.get("status", status); break
                else:
                    status = f"{status} (status check not available; check Procore)"; break
            print(f"   upload {uid}: {len(chunk)} files -> {status}")
            for p in chunk: log.append([st, name, sid, uid, status, os.path.basename(p)])
    if go and log:
        lp = os.path.join(folder, "_procore_push_log.csv")
        with open(lp, "a", newline="", encoding="utf-8") as f:
            w = csv.writer(f); [w.writerow([datetime.datetime.now().isoformat(timespec="seconds")] + r) for r in log]
        print("log ->", lp, "\nNow in Procore: open each set, Review, Confirm all, Publish and distribute.")
    if not go: print("\nDry run only. Add --go to create sets and upload.")



# ---------------------------------------------------------------- Documents (specs, reports, certificates ...)
TYPE_FOLDER = {"Specification": "Specifications", "Report": "Reports", "Plan": "Plans", "Schedule": "Schedules",
               "Certificate": "Certificates", "Model": "Models", "Drawing": "Contract set binders"}
SUPERSEDED = "_Tender and superseded issues"

def _rev_rank(r):
    r = (r or "").upper()
    if r.isdigit(): return 200 + int(r)
    if len(r) == 1 and r.isalpha(): return 100 + ord(r)
    return 50

def _spec_split(files):
    """Within one Specification folder: per discipline keep the newest non-tender issue as current;
    tender 'Contract Set' copies and older issues go to SUPERSEDED. Disciplines with only a contract-set copy keep it current."""
    import re
    def disc(fn):
        m = re.search(r"-(AR|EL|FR|HY|ME|LA)-SP", fn)
        if m: return m.group(1)
        if "ARCHITECTURAL SPECIFICATION" in fn.upper(): return "AR"
        return None
    def rev(fn):
        parts = os.path.splitext(fn)[0].split("_")
        return parts[1] if len(parts) >= 3 else ""
    groups = {}
    for f in files: groups.setdefault(disc(os.path.basename(f)), []).append(f)
    out = {}
    for d, fs in groups.items():
        if d is None:
            for f in fs: out[f] = None; continue
        live = [f for f in fs if "CONTRACT SET" not in os.path.basename(f).upper()]
        keep = max(live, key=lambda f: _rev_rank(rev(os.path.basename(f)))) if live else max(fs, key=lambda f: _rev_rank(rev(os.path.basename(f))))
        for f in fs: out[f] = None if f == keep else SUPERSEDED
    return out

def _root_folder(pid):
    r = call("GET", f"/rest/v1.0/folders?project_id={pid}")
    return r

def _child_folder(pid, parent, name, go):
    node = call("GET", f"/rest/v1.0/folders/{parent}?project_id={pid}") if parent else _root_folder(pid)
    for f in node.get("folders", []):
        if f.get("name") == name: return f["id"], {x.get("name") for x in call("GET", f"/rest/v1.0/folders/{f['id']}?project_id={pid}").get("files", [])}
    if not go: return None, set()
    pid_parent = parent or node.get("id")
    for body in ({"folder": {"name": name, "parent_id": pid_parent}}, {"name": name, "parent_id": pid_parent}):
        r = call("POST", f"/rest/v1.0/folders?project_id={pid}", body, soft=True)
        if "_error" not in r: return r["id"], set()
    sys.exit(f"Could not create folder '{name}': HTTP {r['_error']} {r['_msg']}")

def _upload_file(pid, folder_id, path):
    b = "----procore" + uuid.uuid4().hex; fn = os.path.basename(path).replace('"', "'")
    parts = [f"--{b}\r\n".encode(), b'Content-Disposition: form-data; name="file[parent_id]"\r\n\r\n', str(folder_id).encode(), b"\r\n",
             f"--{b}\r\n".encode(), b'Content-Disposition: form-data; name="file[name]"\r\n\r\n', fn.encode(), b"\r\n",
             f"--{b}\r\n".encode(), f'Content-Disposition: form-data; name="file[data]"; filename="{fn}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode(),
             open(path, "rb").read(), b"\r\n", f"--{b}--\r\n".encode()]
    return call("POST", f"/rest/v1.0/files?project_id={pid}", raw=b"".join(parts), ctype="multipart/form-data; boundary=" + b)

def docs(folder, root_name="Aconex - Consultant documents", only=None, go=False):
    """<folder>/<station or 'Both stations'>/<Type>/files -> Procore Documents: <root>/<Type folder>/[<_Tender and superseded>]/file"""
    c = creds(); plan = []
    for st in sorted(os.listdir(folder)):
        sp = os.path.join(folder, st)
        if not os.path.isdir(sp) or st.startswith("_"): continue
        targets = list(c["projects"].items()) if st == "Both stations" else [(st, c["projects"][st])] if st in c["projects"] else []
        for typ in sorted(os.listdir(sp)):
            tp = os.path.join(sp, typ)
            if not os.path.isdir(tp) or typ not in TYPE_FOLDER: continue
            files = sorted(os.path.join(tp, f) for f in os.listdir(tp) if os.path.isfile(os.path.join(tp, f)))
            sub = _spec_split(files) if typ == "Specification" else {f: None for f in files}
            for tst, pid in targets:
                if only and tst != only: continue
                for f in files: plan.append((tst, pid, TYPE_FOLDER[typ], sub[f], f))
    from collections import Counter
    for (tst, tf, sb), n in sorted(Counter((p[0], p[2], p[3] or "") for p in plan).items()):
        print(f"{tst} | {root_name} / {tf}{' / ' + sb if sb else ''} | {n} files")
    if not go:
        print(f"\n{len(plan)} uploads planned. Dry run only. Add --go to create folders and upload."); return
    cache = {}; log = []; done = skipped = 0
    for tst, pid, tf, sb, f in plan:
        key = (pid, tf, sb)
        if key not in cache:
            rid, _ = _child_folder(pid, None, root_name, True)
            tid, names = _child_folder(pid, rid, tf, True)
            if sb: tid, names = _child_folder(pid, tid, sb, True)
            cache[key] = (tid, names)
        tid, names = cache[key]
        name = os.path.basename(f)
        if name in names: skipped += 1; print(f"   exists, skipped: {tst} / {tf} / {name}"); continue
        r = _upload_file(pid, tid, f); names.add(name); done += 1
        print(f"   uploaded: {tst} / {tf}{' / ' + sb if sb else ''} / {name}")
        log.append([datetime.datetime.now().isoformat(timespec="seconds"), tst, tf, sb or "", name, r.get("id", "")])
    lp = os.path.join(folder, "_procore_docs_log.csv")
    with open(lp, "a", newline="", encoding="utf-8") as fh: csv.writer(fh).writerows(log)
    print(f"\nuploaded {done}, skipped {skipped} (already there). log -> {lp}")

if __name__ == "__main__":
    a = sys.argv[1:]
    if not a: sys.exit(__doc__)
    def opt(k, d=None):
        return a[a.index(k) + 1] if k in a else d
    cmd = a[0]
    if cmd == "login": login("--manual" in a)
    elif cmd == "whoami": whoami()
    elif cmd == "sets":
        for s in list_sets(creds()["projects"][a[1]]): print(s.get("id"), s.get("name"), s.get("date"))
    elif cmd == "push":
        push(a[1], opt("--date") or sys.exit("--date dd.mm.yy required"), opt("--set-prefix", "TX"), opt("--only"),
             int(opt("--limit")) if opt("--limit") else None, "--go" in a, "--into-existing" in a, opt("--set-suffix", ""))
    elif cmd == "docs":
        docs(a[1], opt("--root", "Aconex - Consultant documents"), opt("--only"), "--go" in a)
    else: sys.exit(__doc__)
