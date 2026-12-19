# Aconex to Procore

**Drawings arrive on Aconex. Site builds from Procore. This tool copies the drawings across, so nobody has to do it by hand.**

Built on a two-site building project, October to December 2026. Project details have been removed from this public copy.

## The problem, in plain words

Think of Aconex as the letterbox and Procore as the noticeboard on site.

Every time an architect or engineer changes a drawing, it lands in the letterbox. Someone has to open it, work out which site it belongs to, name it properly and pin it on the right noticeboard. If they miss one, or pin up the old one, site builds the wrong thing.

This tool does the carrying and the pinning. A person still checks it before site sees it.

## How you use it

Once it is set up, you don't need to know any code. Pick one of three ways:

| Way | What you do |
|---|---|
| **1. Just ask** (how we ran it) | Send a normal message to the AI chat agent, Claude: *"A new transmittal came in from the structural engineer, push it to Procore please."* Claude runs the tool and tells you what it did. |
| **2. On a schedule** | Ask Claude to run it at a set time, for example every weekday at 7 am. You get a short report of anything new. |
| **3. Watch for arrivals** | Ask Claude to keep checking Aconex and start by itself when a new transmittal turns up. |

Ways 2 and 3 can be set up but are **not switched on yet**. For both, the computer has to be on and signed in. Start by having them stop after the practice run, so a person says "go" before anything is uploaded.

Other messages that work:

- "Check Aconex for new mail and transmittals. Don't push anything."
- "Did every drawing from last week's transmittals make it into Procore?"
- "File the new drawings in the Current Set folder and move the old ones to Superseded."

## What happens when it runs

1. **Collect.** It opens Aconex and downloads the new mail and drawings. It only reads. It can't send, change or delete anything on Aconex.
2. **Sort.** It puts each drawing PDF in a folder for the right site and trade, named with its number, revision and title. CAD files and models are left out.
3. **Check.** It compares the new drawings with what is already in Procore and flags anything odd (see "Same rev, different drawing" below).
4. **Practice run.** It lists what it *would* upload. Nothing is sent yet.
5. **Upload.** It sends the drawings to Procore, 10 at a time, into a set named after the date and trade, for example `TX 17.12.26 | Structural IFC`.
6. **File.** The new drawings go in the job's Current Set folder. The old ones move to a dated Superseded folder.

## What a person still does

**The drawings are not live until you do this.** In Procore, for each site:

1. Open Drawings and find the new set.
2. Click **Review**. Check the number, revision and title on each sheet against its title block. A big set is split into groups of 10, so check every group.
3. Click **Confirm all**.
4. Click **Publish**.

Also check whether the consultant marked the drawings **For Information** or **For Construction**. The tool doesn't decide that for you.

## The safety rules

- It only reads from Aconex.
- It always does a practice run first.
- It never deletes drawings. Old copies go to Superseded.
- It never publishes. A person does that.
- Passwords and keys stay on the computer that runs it, never in this repository.

## Two things to watch

**Same rev, different drawing.** Sometimes a consultant changes a drawing but leaves it at the same revision, with the same file name. The two look identical in a list. So compare the files themselves and the transmittal dates, not just the revision. The best fix is to ask the consultant to reissue at the next revision.

**Interrupted uploads.** If the computer restarts halfway, don't just run it again. First ask Claude to check which drawings reached Procore, then send only the missing ones.

The full story of what went wrong and how it was fixed is in [CHANGELOG.md](CHANGELOG.md).

---

## For whoever sets it up

Do this once per computer. It takes about 15 minutes, and [docs/SETUP-NEW-PC.md](docs/SETUP-NEW-PC.md) has every click.

1. **Install Python 3.12 or later**, then run `pip install openpyxl` and `pip install -e .` in this folder.
2. **Aconex key.** In the Oracle Construction and Engineering lobby, add an OAuth client (type: Installed Application, redirect `http://127.0.0.1:8765/callback`). Put its client id in `%USERPROFILE%\.aconex\creds.json`, using [config/aconex-creds.example.json](config/aconex-creds.example.json).
3. **Procore key.** In the Procore developer portal, create or reuse the company's app. A Procore company admin may need to install it. Put the keys, project ids and drawing area ids in `%USERPROFILE%\.procore\creds.json`, using [config/creds.example.json](config/creds.example.json).
4. **Sign in** to each system once, with your own login (commands below).
5. **Never commit keys.** `creds.json` and `token.json` must not go in this repository, Dropbox or email.

Aconex sign-in lasts 7 days without use. After that it asks you to sign in again, so a schedule should run at least weekly.

## Technical reference

| File or folder | What it is | State |
|---|---|---|
| `aconex/aconex_mail.py` | Downloads Aconex mail and transmittals (read-only) | In use |
| `v1/procore_push.py` | Uploads drawings and documents to Procore | In use |
| `v1/procore_prep.py` | Builds upload folders from an Aconex register export | Used October to November 2026 |
| `src/aconex_procore/` | Version 2: plan and verify work, the upload step was never built | Not needed for daily use |

```powershell
# sign in (once)
python aconex\aconex_mail.py login
python v1\procore_push.py login
python v1\procore_push.py whoami

# 1. collect new Aconex mail and attachments
python aconex\aconex_mail.py sync --project <aconex project id> --out "<mail folder>" --attachments

# 2. build the upload folder: <pack>\<site>\<NN. Discipline>\NUMBER_REV_TITLE.pdf  (see docs\RUNBOOK.md)

# 3. practice run, then the real one
python v1\procore_push.py push "<pack>" --date 17.12.26 --set-suffix "IFC"
python v1\procore_push.py push "<pack>" --date 17.12.26 --set-suffix "IFC" --go
```

More detail: [docs/RUNBOOK.md](docs/RUNBOOK.md) (each transmittal), [docs/TECHNICAL-DESIGN.md](docs/TECHNICAL-DESIGN.md) (how it is built).

Tests: `python -m unittest discover -s tests` (after `pip install -e .`; no network needed).

New job: copy `config/example.json` and change the project ids, drawing areas and number prefixes. Do the same in `creds.json`. The example uses `S01` and `S02` as the number prefixes for Site A and Site B. `aconex/aconex_mail.py` (`SITE_DIR` and `cmd_current`) and `v1/procore_prep.py` (`STATION`) hold the same prefixes, so change them there too.
