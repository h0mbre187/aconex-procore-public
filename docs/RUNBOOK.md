# Runbook: a new Aconex issue to Procore

Rev 1, 17.12.26. There are two ways to do it:

- **Route A, ask Claude.** How every transmittal from 08.12.26 was done. Use this one.
- **Route B, by hand.** The original steps, from an Aconex register export. Use it if Claude isn't available.

## Route A: ask Claude

Send: *"A new transmittal came in, push it to Procore please."* Claude follows these steps:

1. **Sync Aconex:** `python aconex\aconex_mail.py sync --project <id> --out "<mail folder>" --attachments`
2. **Read the transmittal's `.md` file** in the mail folder. Its attachment list gives the number, revision and title of every document.
3. **Build the pack.** One folder per transmittal, PDFs only (no DWG, RVT or IFC):
   `<Procore uploads>\dd.mm.yy - <transmittal no>\<station>\<NN. Discipline>\NUMBER_REV_TITLE.pdf`
   Check the number, revision and title against the title block. If they differ, the title block wins.
4. **Check for rev clashes.** If Procore already holds that revision, compare the files. Different content at the same revision is a clash: report it.
5. **Practice run:** `python v1\procore_push.py push "<pack>" --date dd.mm.yy`. Add `--set-suffix "IFC"` for a construction issue.
6. **Upload:** the same command with `--go`, once a person has said to push.
7. **If it was interrupted,** read Procore first and upload only the sheets that are missing. Don't run the whole pack again.
8. **File it.** New drawings to `4. Current Set`, old ones to `5. Superseded\<date>`, then the same in SharePoint. A same-name reissue must replace the old file. Never delete.
9. **Report:** what was uploaded, rev clashes, For Information or For Construction, and what was skipped.

Then a person does Review, Confirm all and Publish in Procore (step 4 below has the checklist).

## Route B: by hand

Allow about 20 minutes per transmittal.

### Once per PC

| Step | Command (PowerShell) |
|---|---|
| Scripts live here | `cd $env:USERPROFILE\code\aconex-to-procore` |
| Get the latest code | `git pull` |
| Install (once) | `pip install openpyxl` then `pip install -e .` |
| Procore sign-in (once, or after "Not signed in" / HTTP 401) | `python v1\procore_push.py login` |
| Check sign-in | `python v1\procore_push.py whoami` (lists both projects) |

`%USERPROFILE%\.procore\creds.json` must exist (client id, secret, company, project and area ids). Never copy it to Dropbox, email or git.

### Each transmittal

Use the transmittal date as `dd.mm.yy` throughout (example `14.11.26`).

**1. Get it from Aconex**

1. Open the transmittal and download all its files. Unzip to `Aconex\Aconex dump dd.mm.yy\`.
2. Export the document register (Documents, select all, Export). Save the `ExportDocs-....xlsx` in the same folder.

**2. Build the upload folder**

```
cd $env:USERPROFILE\code\aconex-to-procore
$D = "$env:USERPROFILE\Aconex\Aconex dump 14.11.26"
python -m aconex_procore register "$D\ExportDocs-....xlsx" --out "$D\register.csv"
python v1\procore_prep.py "$D\register.csv" "$D" "$D\Procore upload"
```

Open `Procore upload\Procore upload manifest ...xlsx`, Errors tab:

| Error | Action |
|---|---|
| NO FILE IN DUMP | Normal: drawing not in this transmittal. Ignore |
| MULTIPLE FILES, FILE MATCHED TWICE | Stop. Fix by hand or ask the tool's owner |
| PDF NOT IN REGISTER | Export the register again (it is older than the files) |
| NOT A DRAWING (ok) | Spec or document: see step 5 |

Then copy the renamed files:

```
python v1\procore_prep.py "$D\register.csv" "$D" "$D\Procore upload" --copy
```

**3. Upload drawings**

```
python v1\procore_push.py push "$D\Procore upload" --date 14.11.26
```

Dry run: read the list (one set per station and discipline, named `TX 14.11.26 | Electrical`). If it is right, run the same command with `--go` on the end.

**4. Review and publish in Procore** (each project: Drawings, set "TX 14.11.26 | ...")

Check every sheet before Confirm:

- [ ] Number matches the manifest (no `1234.` or other consultant prefix)
- [ ] Rev matches, including leading zeros (`02` not `2`)
- [ ] Title has no rev stuck on the front (`00_EQUIPMENT SCHEDULES` is wrong)
- [ ] Discipline is right (type it on the first sheet if it is new)
- [ ] It shows as a **new revision** of an existing drawing, not a new drawing. If it is a new drawing, the number is wrong: fix it before publishing

Then Publish and Distribute to the site team.

**5. Specifications and documents in the transmittal** (by hand, no script)

- Specification: Specifications, Upload, set `Current specs`. Use the **same Number** as before (`EL-SP-0000-001` etc.) so it stacks as a new revision. Description and Rev from Aconex. Publish.
- Document site needs (plan, report, schedule, certificate): Documents, `Aconex - Consultant documents`, matching folder, drag it in. Delete the old issue from that folder.
- Everything else: leave it on Aconex.

**6. Check it worked**

- [ ] Drawings log: every sheet in the transmittal shows the new rev (filter by set `TX 14.11.26`)
- [ ] No new duplicate drawing numbers in the log
- [ ] `Procore upload\_procore_push_log.csv` lists every file as uploaded

**7. Update the local current set** (only if you keep one)

Move the old revisions to `5. Superseded\<date>\` and copy in the new ones. Never delete.

## When something goes wrong

| Message | Fix |
|---|---|
| `Run: python procore_push.py login` or HTTP 401 | `python v1\procore_push.py login` |
| HTTP 403 | The app needs installing by a Procore company admin (App Management), or your role lacks the tool |
| `skipped: set already exists` | That transmittal was already uploaded, or was interrupted: check Procore first. Add `--into-existing` only if you mean to add more files to it |
| `git` or `python` not recognised | Close and reopen PowerShell |
| Anything else | Copy the whole PowerShell window to Claude or the tool's owner |

## Coming next (v2)

`aconex-procore plan` and `verify` replace steps 2, 4 (number and rev checks) and 6 once the direct upload is proven in the Procore sandbox. Until then use the steps above.
