# aconex-procore: technical design

Rev 0, 6 Nov 2026. Status: phase 1 (plan and verify built and tested, apply not yet built).

> **Update 17.12.26.** This is the 6 Nov design, kept for reference. Since then:
> - Direct upload (section 6) is live in `v1/procore_push.py` as of 04.12.26. New revisions still go through review.
> - Aconex transmittals are downloaded with `aconex/aconex_mail.py`, not a register export.
> - The v2 `apply` step was not built. See `CHANGELOG.md` for the current state and known gaps.

## 1. Purpose

The builder runs document control in two systems. The client and consultants issue through Aconex; site teams and subcontractors work from Procore. Every consultant issue has to be copied from Aconex into Procore with the right drawing number, revision, title and discipline, and nothing else may change.

Done by hand this is slow and error-prone. This tool does it with a script, and checks its own work by reading Procore back.

## 2. What v1 taught us (Oct to Nov 2026)

v1 is in `v1/` and is live. It loaded the baseline (251 sheets over two Procore projects), the structural issue of 16 Oct and the services issue of 29 Oct.

v1 renames each PDF to `Number_Rev_Title.pdf` and lets Procore read number and revision from the file name. Every fault we hit came from that step:

| Date | Fault | Cause |
|---|---|---|
| 12 Oct | Titles came in as `C_GROUND FLOOR PLAN`, rev blank | Upload setting "Rev is after first underscore" not ticked |
| 12 Oct | Every sheet tagged Architectural | Procore maps a leading "A" to Architectural; disciplines can only be created on the review page |
| 29 Oct | 9 Site A electrical sheets became new drawings instead of new revisions | Baseline sheets had been read with the consultant prefix `1234.` in the number |
| 6 Nov | `S02-ME-DWG-8000-001` title `00_EQUIPMENT SCHEDULES` | Procore's file-name parser on API uploads |
| 6 Nov | `S02-EL-DWG-0000-001` title `02_COVER SHEET`, rev `2` | Same parser, and leading zero dropped |

Conclusion: let the Aconex register decide number, revision and title, and stop asking Procore to guess them from a file name.

## 3. v2 in one line

Read the Aconex register and download as they are, work out exactly what must change in Procore, show that list to a person, upload with the number and revision stated, then read Procore back and prove it matches Aconex.

## 4. Pipeline

```
Aconex register export ─┐
                        ├─► match ─► plan ─► (person reads plan.csv) ─► apply --go ─► verify
Aconex download (dump) ─┘              ▲                                                 │
Procore snapshot ──────────────────────┘◄────────────────────────────────────────────────┘
```

| Step | Command | Writes to Procore | Output |
|---|---|---|---|
| Snapshot | `snapshot` | No | `procore_now.json`: every drawing number and current rev per project |
| Plan | `plan` | No | `plan.csv`: one line per register drawing with an action |
| Apply | `apply --go` | Yes | Uploads only the NEW DRAWING and NEW REVISION lines; `apply_log.csv` |
| Verify | `verify` | No | Every register drawing compared with Procore; exit code 1 on any mismatch |

Plan actions:

| Action | Meaning | Apply does |
|---|---|---|
| NEW DRAWING | Number not in Procore | Create drawing, upload rev 1 |
| NEW REVISION | Procore holds an older rev | Upload against the existing drawing id |
| UP TO DATE | Procore already holds this rev | Nothing |
| PROCORE AHEAD | Procore holds a later rev in the same scheme | Nothing; person checks |
| BLOCKED | No file in the download, or two candidate files | Nothing; person fixes |

A download that only holds one transmittal is fine: register rows with no file are UP TO DATE when Procore already has that rev, and BLOCKED only when Procore does not.

## 5. Design rules

1. **The Aconex register is the source of truth** for number, revision, title, discipline and issue date. File names are only used to find files.
2. **Nothing is renamed.** The Aconex download is read in place.
3. **Dry run by default.** Only `apply --go` writes, and only from a saved `plan.csv` a person has read.
4. **Never delete or overwrite in Procore.** The tool adds sets and revisions. Clean-up stays manual.
5. **Idempotent.** Running apply twice does nothing the second time: each line is checked against a fresh snapshot before upload, and each upload carries a key of number + rev + file SHA-256 recorded in `apply_log.csv`.
6. **Prove it.** Verify reads Procore back after every apply. The job is not done until verify passes.
7. **Revisions are text.** `00` is not `0`. Leading zeros are kept everywhere.
8. **Across revision schemes, do not guess.** P-revs, letters and numbers are ordered only within their own scheme. A change of scheme (C to 00) is taken from the register and flagged on the plan line.
9. **Secrets never in the repo or Dropbox.** `%USERPROFILE%\.procore\creds.json` and `token.json` only. `.gitignore` blocks both.
10. **Standard library only** for the runtime (openpyxl only to read an .xlsx register). It must run on a locked-down Windows PC with plain Python.

## 6. Procore API use

Confirmed working in v1 (production):

| Call | Use |
|---|---|
| `GET /rest/v1.0/me` | Sign-in check |
| `GET /rest/v1.0/projects/{id}?company_id=` | Project check |
| `GET/POST /rest/v1.0/projects/{id}/drawing_sets` | Find or create the set (`{"name", "date"}`) |
| `POST /rest/v1.0/projects/{id}/drawing_uploads` (multipart, `files[]`) | v1 file-name upload |

Planned for v2 apply, from Procore's direct-upload method. **Not yet tested on our account; confirmed in the sandbox in phase 1b before any live use:**

1. Create Upload (project) to get an upload UUID and a storage URL with form fields.
2. POST the PDF to that URL with those fields.
3. Create Drawing Upload with `drawing_set_id`, `drawing_area_id` and `drawing_log_imports[]` of `{upload_uuid, drawing_id, default_revision, drawing_date}`. With `drawing_id` supplied, the revision attaches to that drawing with no OCR and no manual review.
4. For a NEW DRAWING, create the drawing first (number, title, discipline) to get its `drawing_id`, then step 3.

Snapshot reads `GET /rest/v1.0/drawing_areas/{area}/drawings`, falling back to the project path. Field names for the current revision are read defensively and confirmed in phase 1b.

Rate limits: retry with backoff on 429 and 5xx only, honouring `Retry-After`. 4xx other than 429 stops the run with the message.

Auth: OAuth authorisation-code flow with a local redirect (`http://127.0.0.1:8765/callback`). Tokens refresh automatically. For company-wide use, see section 10.

## 7. Code layout

```
src/aconex_procore/
  register.py   read the Aconex export (CSV or .xlsx)
  rules.py      station by number prefix, drawing / document / skip; values from config/<job>.json
  match.py      register row -> file in the download, by number with boundary and rev tag
  plan.py       compare with Procore snapshot, produce actions
  procore.py    REST client: OAuth, retries, paging, multipart
  snapshot.py   read Procore drawings into {station: {number: {id, rev}}}
  cli.py        login, whoami, snapshot, plan, verify, apply
config/
  example.json  per-job settings (project ids, areas, station prefixes, exclusions); no secrets
  creds.example.json
tests/          unit tests, no network
v1/             the scripts used live, job details replaced by placeholders
```

New job = new `config/<job>.json`. No code change.

## 8. Testing

| Level | What | Where |
|---|---|---|
| Unit | Register parsing, leading zeros, station and kind rules, matching (consultant prefix, near-miss numbers, rev tags), plan actions, rev order, client retry and headers | `tests/`, runs in under a second, no network: `python -m unittest discover -s tests` |
| Real data | `plan` against the live register of 6 Nov and the 29 Oct services download: 54 of 54 files matched, nothing mis-matched | Run 6 Nov 2026 |
| Sandbox | Every apply call against Procore's developer sandbox before live | Phase 1b |
| Live check | `verify` after every apply; exit code fails the run | Every run |

## 9. Rollout

| Phase | Scope | Exit test | Status |
|---|---|---|---|
| 0 | v1 live on the first job | Baseline and two transmittals loaded | Done |
| 1a | Plan and verify, offline tests | Unit tests pass; real register and download match | Done 6 Nov |
| 1b | Snapshot and apply in the Procore sandbox | Upload 5 revisions and 2 new drawings; verify passes; second apply does nothing | Next |
| 2 | Apply live on the first job, next consultant transmittal | Verify passes on both projects; no manual review needed | |
| 3 | Second job | New config file only, no code change | |
| 4 | Company-wide | See section 10 | |

v1 stays the fallback until phase 2 passes twice.

## 10. Company-wide (phase 4)

- **Service account.** Move from one user's sign-in to a Procore Developer Managed Service Account, installed once by a company admin, so uploads do not depend on one person's login or role.
- **Where it runs.** A company-managed Windows PC or small server with Python, approved by IT (work laptops often block unsigned scripts). A packaged, signed executable is an option.
- **Aconex side.** Aconex mail and document APIs can replace the manual register export and download. Same plan and verify steps after.
- **Ownership.** One document controller owns the configs and reads every plan before apply. A second person can run it from this README.
- **Audit.** `plan.csv`, `apply_log.csv` and the verify output are filed with the transmittal.

## 11. Known gaps and risks

| Item | Risk | Handling |
|---|---|---|
| Direct-upload endpoints | Closed 04.12.26 | In live use in `v1/procore_push.py` |
| Discipline on new drawings | Procore may need the discipline created first | Map Aconex discipline to Procore discipline id in config; create missing ones once by hand |
| Publish and distribute | No confirmed API | Stays a manual click in Procore after verify |
| Partial or duplicate downloads | Wrong file picked | Matching blocks rather than guesses; two candidates = BLOCKED |
| Revision scheme changes | Wrong "latest" | Register wins; flagged on the plan line |
| Documents tool (specs, reports) | v1 `docs` command untested on 6 Nov | Port to v2 after first live run |
