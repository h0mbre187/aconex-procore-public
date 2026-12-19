"""Thin Procore REST client. Standard library only, so it runs on a locked-down Windows PC with plain Python.

Credentials never live in the repo: %USERPROFILE%\\.procore\\creds.json and token.json (see config/creds.example.json).
"""
from __future__ import annotations

import json
import os
import random
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

HOME = Path(os.path.expanduser("~")) / ".procore"
AUTH = "https://login.procore.com/oauth/authorize"
TOKEN_URL = "https://login.procore.com/oauth/token"
API = "https://api.procore.com"
REDIRECT = "http://127.0.0.1:8765/callback"


class ProcoreError(RuntimeError):
    def __init__(self, method, path, code, body):
        hint = ""
        if code == 401:
            hint = " (sign in again: aconex-procore login)"
        elif code == 403:
            hint = " (app not installed for this company in App Management, or your role lacks this tool)"
        super().__init__(f"{method} {path} -> HTTP {code}{hint}\n{body[:800]}")
        self.code, self.body = code, body


class Client:
    def __init__(self, home: Path = HOME, opener=urllib.request.urlopen, sleep=time.sleep):
        self.home, self._open, self._sleep = Path(home), opener, sleep
        self.creds = json.loads((self.home / "creds.json").read_text())
        self.company_id = self.creds["company_id"]

    # ---- auth
    def _form(self, url, data):
        req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(), method="POST",
                                     headers={"Content-Type": "application/x-www-form-urlencoded"})
        return json.load(self._open(req, timeout=60))

    def _save(self, t):
        t["obtained"] = time.time()
        p = self.home / "token.json"
        p.write_text(json.dumps(t))
        try:
            os.chmod(p, 0o600)
        except OSError:
            pass

    def login_url(self, state):
        return AUTH + "?" + urllib.parse.urlencode({"response_type": "code", "client_id": self.creds["client_id"],
                                                    "redirect_uri": REDIRECT, "state": state})

    def exchange(self, code):
        self._save(self._form(TOKEN_URL, {"grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT,
                                          "client_id": self.creds["client_id"], "client_secret": self.creds["client_secret"]}))

    def token(self):
        p = self.home / "token.json"
        if not p.exists():
            sys.exit("Not signed in. Run: aconex-procore login")
        t = json.loads(p.read_text())
        if time.time() - t.get("obtained", 0) > t.get("expires_in", 5400) - 300:
            t = self._form(TOKEN_URL, {"grant_type": "refresh_token", "refresh_token": t["refresh_token"],
                                       "client_id": self.creds["client_id"], "client_secret": self.creds["client_secret"]})
            self._save(t)
        return t["access_token"]

    # ---- calls
    def call(self, method, path, body=None, raw=None, ctype=None, headers=None, retries=4):
        h = {"Authorization": "Bearer " + self.token(), "Procore-Company-Id": str(self.company_id)}
        h.update(headers or {})
        data = None
        if body is not None:
            data, h["Content-Type"] = json.dumps(body).encode(), "application/json"
        elif raw is not None:
            data, h["Content-Type"] = raw, ctype
        url = path if path.startswith("http") else API + path
        for attempt in range(retries + 1):
            try:
                r = self._open(urllib.request.Request(url, data=data, method=method, headers=h), timeout=600)
                txt = r.read()
                return json.loads(txt) if txt else {}
            except urllib.error.HTTPError as e:
                msg = e.read().decode(errors="replace")
                # retry only what is safe to retry: rate limit and server errors
                if e.code in (429, 500, 502, 503, 504) and attempt < retries:
                    wait = float(e.headers.get("Retry-After") or 0) or (2 ** attempt + random.random())
                    self._sleep(min(wait, 60))
                    continue
                raise ProcoreError(method, path, e.code, msg) from None

    def get_all(self, path, per_page=100):
        """GET every page of a list endpoint."""
        out, page = [], 1
        sep = "&" if "?" in path else "?"
        while True:
            batch = self.call("GET", f"{path}{sep}page={page}&per_page={per_page}")
            if not isinstance(batch, list):
                return batch
            out += batch
            if len(batch) < per_page:
                return out
            page += 1


def multipart(fields: dict, files: list[tuple[str, str, bytes, str]]):
    """files = [(field, filename, bytes, content_type)] -> (body, content-type header)."""
    b = "----aconexprocore" + uuid.uuid4().hex
    out = []
    for k, v in fields.items():
        out += [f"--{b}\r\n".encode(), f'Content-Disposition: form-data; name="{k}"\r\n\r\n'.encode(), str(v).encode(), b"\r\n"]
    for field, name, data, ct in files:
        name = name.replace('"', "'")
        out += [f"--{b}\r\n".encode(),
                f'Content-Disposition: form-data; name="{field}"; filename="{name}"\r\nContent-Type: {ct}\r\n\r\n'.encode(),
                data, b"\r\n"]
    out.append(f"--{b}--\r\n".encode())
    return b"".join(out), "multipart/form-data; boundary=" + b


def new_state():
    return secrets.token_urlsafe(16)
