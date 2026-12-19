#!/usr/bin/env python3
"""
aconex_mail.py  -  read-only Aconex mail export, OAuth 2.0 (Installed Application, PKCE)

Setup (once):
  1. Lobby (https://constructionandengineering.oraclecloud.com) > OAuth Clients > Add:
       Resource application: Aconex | Integration type: Installed Application
       Redirect URL: http://127.0.0.1:8765/callback
     Copy the Client ID.
  2. Create  %USERPROFILE%\\.aconex\\creds.json  (Windows)  or  ~/.aconex/creds.json:
       {"client_id": "the Client ID"}
  3. First run opens your browser for the normal Aconex / Lobby sign-in. Tokens are cached in
     ~/.aconex/token.json (access token 1 hour, refresh token 7 days; refreshed automatically).

Usage:
  python aconex_mail.py projects
  python aconex_mail.py search --project 1234567890 --box inbox --since 2026-10-01 --out "D:\\Jobs\\Example\\Aconex Mail"
  python aconex_mail.py search --project 1234567890 --box sent  --query "page turn" --max 50 --out ./out
  python aconex_mail.py get    --project 1234567890 --mail 2719859203 --out ./out --attachments
  python aconex_mail.py sync   --project 1234567890 --since 2026-10-01 --out "D:\\Jobs\\Example\\Aconex Mail"
      incremental: inbox to --out, sent to --out/Sent; remembers where it got to; --since only on the first run
  python aconex_mail.py login --manual     (headless machine: paste the redirect URL back)
  python aconex_mail.py current --project 1234567890 --folder "<Aconex Mail folder>" --out "D:\\Jobs\\Example\\Drawings" [--ext pdf] [--dry-run]
      Reads the transmittal attachment lists already in the folder, works out the latest revision of every document,
      downloads it into <out>/<site>/4. Current Set/<discipline>/ (file names untouched), moves anything it supersedes
      to <out>/<site>/5. Superseded/<yyyy-mm-dd>/, and writes <out>/_Current Set register.xlsx. Never deletes.

Writes one markdown file per mail (<MailNo> - <subject>.md): header fields, body as text, attachment
list; --attachments also downloads the files into a subfolder named after the mail number.
Never sends, replies, marks or changes anything on Aconex.
"""
import argparse, base64, hashlib, html, json, os, re, secrets, sys, threading, time, webbrowser
import urllib.request, urllib.parse, urllib.error, http.client
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from datetime import datetime, timezone

LOBBY = "https://constructionandengineering.oraclecloud.com"
API = "https://api.aconex.com"
REDIRECT = "http://127.0.0.1:8765/callback"
CFG_DIR = Path.home() / ".aconex"
INLINE_MIN_BYTES = 8 * 1024   # smaller inline images are logos/icons and are dropped
CREDS = CFG_DIR / "creds.json"
TOKENS = CFG_DIR / "token.json"

# ---------- auth ----------
def load_client_id():
    if not CREDS.exists(): sys.exit(f"Missing {CREDS}. See the header of this script.")
    c = json.loads(CREDS.read_text(encoding="utf-8-sig"))
    if not c.get("client_id"): sys.exit("creds.json needs {\"client_id\": \"...\"}")
    return c["client_id"].strip()

def post_form(url, data):
    body = urllib.parse.urlencode(data).encode()
    req = urllib.request.Request(url, data=body, method="POST")
    req.add_header("Content-Type", "application/x-www-form-urlencoded")
    req.add_header("Accept", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        sys.exit(f"HTTP {e.code} at token endpoint\n{e.read().decode('utf-8','replace')[:800]}")

def save_tokens(t):
    t["obtained_at"] = int(time.time())
    CFG_DIR.mkdir(exist_ok=True)
    TOKENS.write_text(json.dumps(t), encoding="utf-8")

def browser_login(client_id, manual=False):
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(48)).rstrip(b"=").decode()
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    got = {}
    if manual:  # headless machine: open the URL anywhere, paste the redirect URL back
        url = f"{LOBBY}/auth/authorize?" + urllib.parse.urlencode({
            "response_type": "code", "client_id": client_id, "redirect_uri": REDIRECT,
            "code_challenge": challenge, "code_challenge_method": "S256", "state": state})
        print("Open this URL in a browser on any machine, sign in, then copy the full address the browser")
        print("ends up on (it starts with http://127.0.0.1:8765/callback and will show an error page) and paste it here.\n")
        print(url + "\n")
        back = input("Paste the redirect URL: ").strip()
        q = urllib.parse.parse_qs(urllib.parse.urlparse(back).query)
        got.update({k: v[0] for k, v in q.items()})
        if "code" not in got: sys.exit("No code in what you pasted.")
        if got.get("state") != state: sys.exit("State mismatch; aborting.")
        t = post_form(f"{LOBBY}/auth/token", {"grant_type": "authorization_code", "code": got["code"],
                                              "redirect_uri": REDIRECT, "client_id": client_id,
                                              "code_verifier": verifier})
        save_tokens(t); return t
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            got.update({k: v[0] for k, v in q.items()})
            self.send_response(200); self.send_header("Content-Type", "text/html"); self.end_headers()
            self.wfile.write(b"<h3>Signed in. You can close this tab and go back to the terminal.</h3>")
        def log_message(self, *a): pass
    srv = HTTPServer(("127.0.0.1", 8765), H)
    th = threading.Thread(target=srv.handle_request, daemon=True); th.start()
    url = f"{LOBBY}/auth/authorize?" + urllib.parse.urlencode({
        "response_type": "code", "client_id": client_id, "redirect_uri": REDIRECT,
        "code_challenge": challenge, "code_challenge_method": "S256", "state": state})
    print("Opening your browser for the Aconex sign-in. If it doesn't open, paste this URL:\n" + url)
    webbrowser.open(url)
    th.join(timeout=300); srv.server_close()
    if "code" not in got: sys.exit(f"No authorisation code received (got {got}). Try again.")
    if got.get("state") != state: sys.exit("State mismatch; aborting.")
    t = post_form(f"{LOBBY}/auth/token", {"grant_type": "authorization_code", "code": got["code"],
                                          "redirect_uri": REDIRECT, "client_id": client_id,
                                          "code_verifier": verifier})
    save_tokens(t); return t

def get_token():
    client_id = load_client_id()
    if TOKENS.exists():
        t = json.loads(TOKENS.read_text(encoding="utf-8"))
        age = time.time() - t.get("obtained_at", 0)
        if age < t.get("expires_in", 3600) - 120: return t["access_token"]
        if t.get("refresh_token") and age < 7 * 86400 - 3600:
            try:
                nt = post_form(f"{LOBBY}/auth/token", {"grant_type": "refresh_token",
                                                       "refresh_token": t["refresh_token"], "client_id": client_id})
                if "refresh_token" not in nt: nt["refresh_token"] = t["refresh_token"]
                save_tokens(nt); return nt["access_token"]
            except SystemExit as e:
                print(f"Refresh failed ({e}); signing in again.")
    return browser_login(client_id)["access_token"]

SKIPPED = []  # mail ids with an attachment that failed; sync leaves them unseen so the next run retries

# ---------- API ----------
def call(path, params=None, raw=False):
    url = API + path
    if params: url += "?" + urllib.parse.urlencode(params, doseq=True)
    req = urllib.request.Request(url)
    req.add_header("Authorization", f"Bearer {get_token()}")
    req.add_header("Accept", "application/octet-stream" if raw else "application/xml")
    try:
        for attempt in range(4):
            try:
                with urllib.request.urlopen(req, timeout=300) as r:
                    data = r.read()
                break
            except (http.client.IncompleteRead, ConnectionError, TimeoutError, urllib.error.URLError) as e:
                if isinstance(e, urllib.error.HTTPError) or attempt == 3: raise
                print(f"  network error on {path} ({type(e).__name__}); retry {attempt + 1} of 3")
                time.sleep(5 * (attempt + 1))
        return data if raw else ET.fromstring(data)
    except urllib.error.HTTPError as e:
        sys.exit(f"HTTP {e.code} on {path}\n{e.read().decode('utf-8','replace')[:800]}")
    except ET.ParseError:
        sys.exit(f"Non-XML response on {path}; first 300 chars:\n{data[:300]!r}")

def strip_ns(tag): return tag.split("}", 1)[-1]
def find(el, name):
    for x in el.iter():
        if strip_ns(x.tag) == name: return x
    return None
def text(el, name, default=""):
    x = find(el, name)
    return (x.text or "").strip() if x is not None and x.text else default
def findall(el, name): return [x for x in el.iter() if strip_ns(x.tag) == name]

def html_to_text(s):
    s = re.sub(r"(?is)<(script|style).*?</\1>", "", s or "")
    s = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>|</li>|</h[1-6]>", "\n", s)
    s = re.sub(r"(?i)<li\b[^>]*>", "- ", s)
    s = re.sub(r"(?i)</td>", "\t", s)
    s = re.sub(r"<[^>]+>", "", s)
    s = html.unescape(s)
    return re.sub(r"\n{3,}", "\n\n", s).strip()

def safe(name): return re.sub(r'[\\/:*?"<>|]+', " ", name).strip()[:120]

# ---------- commands ----------
def cmd_projects(a):
    root = call("/api/projects")
    for p in findall(root, "Project"):
        pid = (text(p,'ProjectID') or text(p,'ProjectId') or text(p,'Id') or text(p,'ID')
               or p.get('ProjectID') or p.get('ProjectId') or p.get('Id') or p.get('id') or '')
        if not pid:  # fall back: first child whose tag ends in 'id'
            for ch in p:
                if strip_ns(ch.tag).lower().endswith('id') and (ch.text or '').strip(): pid = ch.text.strip(); break
        print(f"{pid}\t{text(p,'ProjectName')}\t{text(p,'ProjectShortName')}")

def search_mail(project, box, query, since, maxn):
    out, page = [], 1
    since_dt = datetime.fromisoformat(since).replace(tzinfo=timezone.utc) if since else None
    while True:
        params = {"mail_box": box, "search_type": "paged", "page_size": 50, "page_number": page,
                  "sort_field": "sentdate", "sort_direction": "DESC"}
        if query: params["search_query"] = query
        root = call(f"/api/projects/{project}/mail", params)
        mails = findall(root, "Mail")
        if not mails: break
        for m in mails:
            sent = text(m, "SentDate")
            try: sent_dt = datetime.fromisoformat(sent.replace("Z", "+00:00"))
            except Exception: sent_dt = None
            if since_dt and sent_dt and sent_dt < since_dt: return out
            out.append(m)
            if maxn and len(out) >= maxn: return out
        ms = find(root, "MailSearch")
        tp = int((ms.get("TotalPages") if ms is not None else 0) or 0)
        if tp and page >= tp: break
        page += 1
        if page > 200: break
    return out

def write_mail(project, mail_id, outdir, attachments=False, summary=None):
    m = call(f"/api/projects/{project}/mail/{mail_id}")
    Path(outdir).mkdir(parents=True, exist_ok=True)
    mailno = text(m, "MailNo") or str(mail_id)
    subject = text(m, "Subject"); sent = text(m, "SentDate")
    fud = find(m, "FromUserDetails")
    frm = text(fud, "Name") if fud is not None else ""
    frm_org = text(fud, "OrganizationName") if fud is not None else ""
    to = [f"{text(r,'Name')} ({text(r,'OrganizationName')}) [{text(r,'DistributionType') or r.get('DistributionType','')}]"
          for r in findall(m, "Recipient")]
    mtype = text(m, "CorrespondenceType") or text(m, "MailTypeName") or text(m, "MailType")
    status = text(m, "Status"); resp_by = text(m, "ResponseRequiredDate") or text(m, "ResponseDate")
    site = text(m, "Attribute1"); thread = text(m, "ThreadId"); inref = text(m, "InRefToMailId")
    # body: the element whose text is HTML (or, failing that, the longest text); the element name varies
    body_tag, raw_body = ("MailData", text(m, "MailData")) if (text(m, "MailData") or "").strip() else ("", "")
    for x in ([] if raw_body else m.iter()):
        tx = (x.text or "").strip()
        if len(tx) > 20 and re.search(r"<(p|div|br|span|table|font)\b", tx, re.I):
            body_tag, raw_body = strip_ns(x.tag), tx; break
    if not raw_body:
        cands = [(len((x.text or "").strip()), strip_ns(x.tag), (x.text or "").strip()) for x in m.iter()
                 if x.text and len(x.text.strip()) > 40 and strip_ns(x.tag) not in ("Subject", "LogoPath", "Footer")]
        if cands: _, body_tag, raw_body = max(cands)
    inline = []   # inline images pasted into the body (sketches, screenshots) arrive as base64 data URIs
    def _keep_img(mo):
        mime, b64 = mo.group(1).lower(), mo.group(2)
        try: data = base64.b64decode(re.sub(r"\s+", "", html.unescape(b64)))
        except Exception: return ""
        if len(data) < INLINE_MIN_BYTES: return ""   # signature logos and icons
        ext = {"jpeg": "jpg", "jpg": "jpg", "png": "png", "gif": "gif", "bmp": "bmp"}.get(mime, "png")
        inline.append((f"inline-{len(inline)+1:02d}.{ext}", data))
        return f"\n[[INLINE_IMG {inline[-1][0]}]]\n"
    if raw_body:
        raw_body = re.sub(r"""(?is)<img\b[^>]*?src\s*=\s*["']?data:image/(\w+);base64,([^"'\s>]+)["']?[^>]*>""", _keep_img, raw_body)
    body = html_to_text(raw_body) if raw_body else ""
    if os.environ.get("ACONEX_DEBUG"):
        lines_ = [f"BODY_TAG {body_tag}"] + sorted({strip_ns(x.tag) for x in m.iter()})
        lines_ += [f"ATTR {strip_ns(x.tag)} {k}={v}" for x in m.iter() for k, v in x.attrib.items()]
        (Path(outdir) / f"_tags_{mail_id}.txt").write_text("\n".join(lines_), encoding="utf-8")
    def any_id(el):
        for k, v in el.attrib.items():
            if k.lower().endswith("id"): return v
        for ch in el:
            if strip_ns(ch.tag).lower().endswith("id") and (ch.text or "").strip(): return ch.text.strip()
        return ""
    atts = []
    for a in findall(m, "RegisteredDocumentAttachment"):   # transmittals: documents from the register
        atts.append({"kind": "doc", "id": any_id(a), "file": text(a, "FileName"), "size": text(a, "FileSize"),
                     "name": f"{text(a,'DocumentNo')} Rev {text(a,'Revision')} {text(a,'Title')} [{text(a,'FileName')}, {text(a,'FileSize')}]"})
    for a in findall(m, "LocalFileAttachment") + findall(m, "Attachment") + findall(m, "MailAttachment"):   # files attached directly to the mail
        if strip_ns(a.tag) == "Attachments": continue
        atts.append({"kind": "file", "id": any_id(a), "file": text(a, "FileName") or text(a, "Name"), "size": text(a, "FileSize"),
                     "name": f"{text(a,'FileName') or text(a,'Name')} [{text(a,'FileSize')}]"})
    outdir = Path(outdir)
    fname = outdir / f"{safe(mailno)} - {safe(subject)}.md"
    if inline:   # always saved (they are part of the body, not optional attachments)
        idir = outdir / safe(mailno); idir.mkdir(parents=True, exist_ok=True)
        for nm, data in inline: (idir / nm).write_bytes(data)
        body = re.sub(r"\[\[INLINE_IMG (\S+)\]\]", lambda mo: f"![{mo.group(1)}]({urllib.parse.quote(safe(mailno))}/{mo.group(1)})", body)
        atts += [{"kind": "inline", "id": "", "file": nm, "size": str(len(data)), "name": f"{nm} [inline image in body, {len(data)//1024} KB]"} for nm, data in inline]
    lines = [f"# {mailno}  {subject}", "", f"- Sent: {sent}", f"- From: {frm} ({frm_org})", f"- Type: {mtype}",
             f"- Status: {status}", f"- Respond by: {resp_by}", f"- Site: {site}",
             f"- Mail ID: {mail_id}", f"- Thread: {thread}", f"- In reply to mail ID: {inref}", "- To/Cc:"]
    lines += [f"    - {t}" for t in to] or ["    - (none parsed)"]
    lines += ["", "## Attachments"] + ([f"- {x['name']}" for x in atts] or ["- none"])
    lines += ["", "## Body", "", body or "(empty)"]
    fname.write_text("\n".join(lines), encoding="utf-8")
    if summary is not None: summary.append(f"| {mailno} | {sent[:10]} | {frm_org} | {subject} | {len(atts)} |")
    if attachments and atts:
        adir = outdir / safe(mailno); adir.mkdir(exist_ok=True)
        exts = [e.strip().lower().lstrip(".") for e in (os.environ.get("ACONEX_EXT") or "").split(",") if e.strip()]
        for x in atts:
            if x["kind"] == "inline": continue
            if not x["id"]: print(f"  no id found for {x['name']}; run with ACONEX_DEBUG=1 and send the _tags file"); continue
            ext = (x["file"] or "").rsplit(".", 1)[-1].lower() if "." in (x["file"] or "") else ""
            if exts and ext not in exts: continue
            target = adir / safe(x["file"] or x["id"])
            if target.exists(): continue
            try:
                data = call(f"/api/projects/{project}/mail/{mail_id}/attachments/{x['id']}", raw=True)
                target.write_bytes(data); print(f"  saved {x['file']} ({len(data)//1024} KB)")
            except SystemExit as e:
                print(f"  attachment {x['name']}: {str(e).splitlines()[0]}")
            except Exception as e:
                print(f"  SKIPPED attachment {x['name']}: {type(e).__name__} (rerun sync to try again)")
                SKIPPED.append(mail_id)
    return fname

def cmd_search(a):
    mails = search_mail(a.project, a.box, a.query, a.since, a.max)
    print(f"{len(mails)} mails matched")
    summary = ["| Mail No | Sent | From org | Subject | Att |", "|---|---|---|---|---|"]
    for m in mails:
        mid = m.get("MailId") or text(m, "MailId")
        f = write_mail(a.project, mid, a.out, a.attachments, summary)
        print(" ", f.name)
    (Path(a.out) / "_index.md").write_text("\n".join(summary), encoding="utf-8")
    print(f"index: {Path(a.out) / '_index.md'}")

def cmd_get(a):
    print(write_mail(a.project, a.mail, a.out, a.attachments))

def cmd_login(a):
    browser_login(load_client_id(), manual=a.manual); print("Signed in; tokens saved to", TOKENS)

def cmd_sync(a):
    """Incremental pull of inbox and sent since the last sync (or --since on first run)."""
    state_f = CFG_DIR / f"sync_{a.project}.json"
    state = json.loads(state_f.read_text()) if state_f.exists() else {}
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    seen_f = out / "_seen_ids.txt"
    seen = set(seen_f.read_text().split()) if seen_f.exists() else set()
    total_new = 0; newest = state.get("newest", "")
    for box, sub in (("inbox", ""), ("sentbox", "Sent")):
        since = state.get(f"since_{box}") or a.since
        if not since: sys.exit("First sync needs --since YYYY-MM-DD")
        mails = search_mail(a.project, box, "", since, 0)
        summary = ["| Mail No | Sent | From org | Subject | Att |", "|---|---|---|---|---|"]
        box_dir = out / sub if sub else out
        n = 0
        for m in mails:
            mid = m.get("MailId") or text(m, "MailId")
            if mid in seen: continue
            write_mail(a.project, mid, box_dir, a.attachments, summary)
            n += 1
            if mid not in SKIPPED: seen.add(mid)
            sd = text(m, "SentDate")
            if sd > newest: newest = sd
        if n:
            idx = box_dir / "_index.md"
            old = idx.read_text(encoding="utf-8").splitlines()[2:] if idx.exists() else []
            idx.write_text("\n".join(summary + old), encoding="utf-8")
        # next run starts from the day before the newest mail we have, overlap is harmless (seen set dedups)
        if newest: state[f"since_{box}"] = newest[:10]
        print(f"{box}: {n} new")
        total_new += n
    state["newest"] = newest; state["last_run"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    state_f.write_text(json.dumps(state)); seen_f.write_text("\n".join(sorted(seen)), encoding="utf-8")
    print(f"{total_new} new mails; state in {state_f}")

# ---------- current set ----------
ATT_RE = re.compile(r"^(?P<doc>\S+) Rev (?P<rev>\S*)\s*(?P<title>.*?)\s*\[(?P<file>.+), (?P<size>\d*)\]$")
DISC = {"AR": "AR", "ST": "ST", "CV": "CV", "EL": "EL", "ME": "ME", "HY": "HY", "FR": "FR", "LA": "LA", "MEP": "ME"}

def rev_key(rev):
    """Comparable revision: digits -> (1, n); letters -> (2, ordinal); mixed/empty -> (0, 0). Only same-type revisions compare."""
    r = (rev or "").strip().upper().replace("REV", "").strip(" .")
    if re.fullmatch(r"\d+", r): return (1, int(r))
    if re.fullmatch(r"[A-Z]{1,2}", r): return (2, sum((ord(ch) - 64) * 26 ** i for i, ch in enumerate(reversed(r))))
    return (0, 0)

def newer(a, b):
    """True if issue a is newer than issue b: higher comparable revision wins, else later transmittal date."""
    ka, kb = rev_key(a["rev"]), rev_key(b["rev"])
    if ka[0] and ka[0] == kb[0] and ka[1] != kb[1]: return ka[1] > kb[1]
    return a["sent"] >= b["sent"]

SITE_DIR = {"A": "Site A", "B": "Site B"}   # change these and the number pattern in cmd_current for your job

def read_transmittals(folder):
    """Parse the markdown files for transmittals and their attachment lists (no API calls)."""
    out = []
    for p in list(Path(folder).glob("*.md")) + list((Path(folder) / "Sent").glob("*.md")):
        if p.name.startswith("_") or "TRANSMIT" not in p.name.upper(): continue
        t = p.read_text(encoding="utf-8", errors="replace")
        head = t.split("## Attachments", 1)[0]
        g = lambda k: (re.search(rf"^- {k}:[ \t]*(.*)$", head, re.M) or [None, ""])[1].strip()
        mailno = (re.match(r"#\s+(\S+)", t) or [None, p.stem.split(" - ")[0]])[1]
        atts = t.split("## Attachments", 1)[1].split("## Body", 1)[0] if "## Attachments" in t else ""
        for line in atts.splitlines():
            if not line.startswith("- "): continue
            x = ATT_RE.match(line[2:].strip())
            if not x: continue
            d = x.groupdict()
            # attachment ids are not in the markdown; we look them up from the mail at download time
            out.append({**d, "mailno": mailno, "mail_id": g("Mail ID"), "sent": g("Sent")[:10], "org": re.sub(r".*\((.*)\)$", r"\1", g("From"))})
    return out

def cmd_current(a):
    try: from openpyxl import Workbook
    except ImportError: sys.exit("pip install openpyxl")
    rows = read_transmittals(a.folder)
    exts = [e.strip().lower().lstrip(".") for e in (a.ext or "pdf").split(",") if e.strip()]
    rows = [r for r in rows if r["file"].rsplit(".", 1)[-1].lower() in exts]
    contract_mails = {m.strip().upper() for m in (a.contract_set or "").split(",") if m.strip()}
    latest = {}; issued_by = {}
    for r in sorted(rows, key=lambda r: (r["sent"], r["mailno"])):
        k = r["doc"].upper()
        issued_by.setdefault(k, set()).add(r["mailno"].upper())
        if k not in latest or newer(r, latest[k]): latest[k] = r
    out = Path(a.out); today = datetime.now().strftime("%Y-%m-%d")
    manifest_f = out / "_manifest.json"
    manifest = json.loads(manifest_f.read_text(encoding="utf-8")) if manifest_f.exists() else {}   # relative path -> {doc, rev, mailno}
    moved = saved = skipped = unsorted = contract = 0
    att_cache = {}
    def att_ids(mail_id):
        if mail_id not in att_cache:
            m = call(f"/api/projects/{a.project}/mail/{mail_id}")
            ids = {}
            for el in findall(m, "RegisteredDocumentAttachment") + findall(m, "LocalFileAttachment"):
                fn = text(el, "FileName"); aid = el.get("attachmentId") or ""
                if fn and aid: ids[fn] = aid
            att_cache[mail_id] = ids
        return att_cache[mail_id]
    reg = []; done_dl = 0; planned = {}
    for k, r in sorted(latest.items()):
        if a.limit and done_dl >= a.limit: break
        # site and discipline from the document number: S01-AR-..., S02-ST-..., also 01-SU-... / 02-SU-...
        mm = re.match(r"S?0([12])-([A-Z]{2,3})-", k)
        site = {"1": "A", "2": "B"}[mm.group(1)] if mm else ""
        disc = DISC.get(mm.group(2), mm.group(2)) if mm else ""
        is_contract = bool(contract_mails) and issued_by[k] <= contract_mails   # only ever issued on the contract-set transmittals
        if not site or not disc:
            unsorted += 1; dest_dir = out / "_Unsorted"
        elif is_contract:
            contract += 1; dest_dir = out / SITE_DIR[site] / "3. Contract Set" / disc
        else:
            dest_dir = out / SITE_DIR[site] / "4. Current Set" / disc
        fname = r["file"]
        # two different documents with the same file name in the same folder: keep both, tag the second with its document number
        if (dest_dir / fname) in planned and planned[dest_dir / fname] != k:
            stem, ext = fname.rsplit(".", 1); fname = f"{stem} [{r['doc']}].{ext}"
            print(f"  NAME CLASH: {r['file']} is also {planned[dest_dir / r['file']]}; saving {k} as {fname}")
        dest = dest_dir / fname; planned[dest] = k
        if len(str(dest)) > 240: print(f"  PATH TOO LONG, skipped: {dest}"); skipped += 1; continue
        rel = dest.relative_to(out).as_posix()
        # supersede: a file this tool placed earlier (per the manifest) for the same document number under a different name
        if not is_contract and site:
            for old_rel, info in list(manifest.items()):
                old = out / old_rel
                if info.get("doc", "").upper() == k and old.name != fname and old.parent == dest_dir and old.exists():
                    sup = out / SITE_DIR[site] / "5. Superseded" / today
                    if a.dry_run: print(f"  would move {old.name} -> {sup}")
                    else: sup.mkdir(parents=True, exist_ok=True); old.replace(sup / old.name); manifest.pop(old_rel, None)
                    moved += 1
        status = "present"
        if dest.exists(): skipped += 1; manifest.setdefault(rel, {"doc": r["doc"], "rev": r["rev"], "mailno": r["mailno"]})
        elif a.dry_run: print(f"  would save {dest}"); status = "to download"
        else:
            aid = att_ids(r["mail_id"]).get(r["file"])
            if not aid: print(f"  no attachment id for {r['file']} on {r['mailno']}"); status = "NOT FOUND"
            else:
                dest_dir.mkdir(parents=True, exist_ok=True)
                try:
                    dest.write_bytes(call(f"/api/projects/{a.project}/mail/{r['mail_id']}/attachments/{aid}", raw=True)); saved += 1; done_dl += 1; status = "downloaded"
                    manifest[rel] = {"doc": r["doc"], "rev": r["rev"], "mailno": r["mailno"], "size": r["size"]}
                    print(f"  saved {site}/{disc}/{fname}")
                    manifest_f.write_text(json.dumps(manifest, indent=1), encoding="utf-8")   # written after every file so an interrupted run leaves a true record
                except SystemExit as e: print(f"  {r['file']}: {str(e).splitlines()[0]}"); status = "ERROR"
        reg.append([site, "Contract Set" if is_contract else disc, r["doc"], r["rev"], r["title"], r["sent"], r["mailno"], r["org"], fname, status])
    wb = Workbook(); ws = wb.active; ws.title = "Current Set"
    ws.append(["Site", "Discipline", "Document", "Rev", "Title", "Issued", "Transmittal", "Issued by", "File", "Status"])
    for row in reg: ws.append(row)
    for c, wd in zip("ABCDEFGHIJ", (6, 12, 26, 6, 48, 11, 24, 26, 34, 12)): ws.column_dimensions[c].width = wd
    ws.freeze_panes = "A2"
    if not a.dry_run:
        out.mkdir(parents=True, exist_ok=True); wb.save(out / "_Current Set register.xlsx"); manifest_f.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print(f"{len(latest)} current documents: {saved} downloaded, {skipped} already present or skipped, {moved} superseded moved, {contract} contract set, {unsorted} unsorted")

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Read-only Aconex mail export (OAuth)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    l = sub.add_parser("login"); l.add_argument("--manual", action="store_true", help="headless: paste the redirect URL instead of a local browser")
    sub.add_parser("projects")
    y = sub.add_parser("sync")
    y.add_argument("--project", required=True); y.add_argument("--since", default="", help="first run only")
    y.add_argument("--out", required=True); y.add_argument("--attachments", action="store_true")
    s = sub.add_parser("search")
    s.add_argument("--project", required=True); s.add_argument("--box", default="inbox", choices=["inbox", "sentbox", "sent"])
    s.add_argument("--query", default=""); s.add_argument("--since", default="")
    s.add_argument("--max", type=int, default=0); s.add_argument("--out", default="./aconex_out")
    s.add_argument("--attachments", action="store_true")
    g = sub.add_parser("get")
    g.add_argument("--project", required=True); g.add_argument("--mail", required=True)
    g.add_argument("--out", default="./aconex_out"); g.add_argument("--attachments", action="store_true")
    cu = sub.add_parser("current"); cu.add_argument("--project", required=True); cu.add_argument("--folder", required=True)
    cu.add_argument("--out", required=True); cu.add_argument("--dry-run", action="store_true")
    cu.add_argument("--contract-set", default="", help="transmittals whose documents go to '3. Contract Set' instead of the current set (comma list; empty string to disable)")
    cu.add_argument("--limit", type=int, default=0, help="stop after this many downloads (for a first small run)")
    for sp in (s, g, y, cu): sp.add_argument("--ext", default="", help="only these extensions, e.g. pdf or pdf,dwg")
    a = ap.parse_args()
    if getattr(a, "ext", ""): os.environ["ACONEX_EXT"] = a.ext
    if getattr(a, "box", None) == "sent": a.box = "sentbox"
    {"login": cmd_login, "projects": cmd_projects, "search": cmd_search, "get": cmd_get, "sync": cmd_sync, "current": cmd_current}[a.cmd](a)
