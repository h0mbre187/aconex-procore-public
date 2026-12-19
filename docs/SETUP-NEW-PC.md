# Setting up on a new PC

About 15 minutes. Do it once per person, per PC.

## Before you start

- **A Procore login** on both projects with Admin on Drawings, Specifications and Documents. Uploading needs it.
- **A PC that allows Python.** Work laptops often block scripts: ask IT first.
- **The app's client id and secret, from the tool's owner** (or your own Procore app). Get them in person or through a password manager, never by email or Teams.

## Steps (PowerShell)

1. **Install Python and Git:**
   ```
   winget install -e --id Python.Python.3.12
   winget install -e --id Git.Git
   ```
   Close PowerShell, open a new window, then check: `python --version` and `git --version`.

2. **Get the code.** Run:
   `git clone <this repository> "$env:USERPROFILE\code\aconex-to-procore"`

3. **Install:**
   ```
   cd "$env:USERPROFILE\code\aconex-to-procore"
   python -m pip install openpyxl
   python -m pip install -e .
   python -m unittest discover -s tests
   ```
   The last line must end with `OK`.

4. **Add the credentials:**
   ```
   mkdir "$env:USERPROFILE\.procore"
   copy "config\creds.example.json" "$env:USERPROFILE\.procore\creds.json"
   notepad "$env:USERPROFILE\.procore\creds.json"
   ```
   Paste the client id and secret over the two placeholders. Replace each 0 with the company, project and drawing area ids, then save. This file stays on this PC only.

5. **Sign in to Procore:** `python v1\procore_push.py login`. A browser window opens. Sign in with **your own** Procore login.

6. **Check:** `python v1\procore_push.py whoami`. It must list both projects by name.

7. **Aconex sign-in** (for the download step):
   - In the Oracle Construction and Engineering lobby, open OAuth Clients and add one: resource application Aconex, type Installed Application, redirect URL `http://127.0.0.1:8765/callback`.
   - Copy `config\aconex-creds.example.json` to `%USERPROFILE%\.aconex\creds.json` and paste in the client id.
   - Run `python aconex\aconex_mail.py login`, then `python aconex\aconex_mail.py projects` to list your projects.

8. **First transmittal:** follow the Runbook, and do the dry run only. Have a second person check it before you run with `--go`.

## If something fails

| Problem | Fix |
|---|---|
| `python` opens the Microsoft Store | Settings, Apps, Advanced app settings, App execution aliases: turn off both python entries, then reopen PowerShell |
| `pip` or `git` not recognised | Close and reopen PowerShell |
| `whoami` gives HTTP 403 | Your Procore role lacks a tool, or the app is not installed for the company (Procore admin, App Management) |
| `whoami` gives HTTP 404 | A project id in creds.json is wrong |
| Anything else | Copy the whole PowerShell window to Claude or the tool's owner |
