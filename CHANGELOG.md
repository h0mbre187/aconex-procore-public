# Changelog

What we ran, what went wrong and what we fixed. Newest first, dates are dd.mm.yy.

The project had two sites, Site A and Site B. "Set" is the name the drawings sit under in Procore. Upload counts come from the push logs.

## The file naming errors, in short

| Seen | What went wrong | Fix |
|---|---|---|
| 12.10.26 | Titles came in as `C_GROUND FLOOR PLAN` with no revision | Tick "Rev is after first underscore" when uploading by hand |
| 29.10.26 | 9 electrical sheets became new drawings, because the first load had read the consultant's own job prefix as part of the number | Every file is named with the Aconex number before upload |
| 06.11.26 | `00_EQUIPMENT SCHEDULES`: the revision ended up in the title. `02` became `2` | Same cause as the next line, properly fixed on 04.12.26 |
| 04.12.26 | Number revisions ("1") weren't recognised. Titles became `1_COVER PAGE` and Procore guessed the revision as "D" | **The tool now sends the revision and title itself.** Procore no longer guesses from the file name |
| 08.12.26 on | Changed drawings reissued at the same Rev 1 with the same file name | Compare the file contents and transmittal date, and flag a "rev clash" before review |
| 17.12.26 | Aconex called a sheet "Sheet 1", its title block said "Sheet 2" | Title block wins; file renamed before upload |

## 20.12.26 - Public copy

- README rewritten in plain English. This changelog rebuilt from the push logs.
- Job details removed. The site prefixes and ids are now placeholders. Two scripts that only suited the original job (documents folder builder and Current Set updater) are left out.
- Added the Aconex download script (`aconex/aconex_mail.py`) and the 04.12.26 upload fix.
- Station lookup now also reads the document number, not just the title. This fixes a failing test.
- Python 3.12 is now the minimum. The upload script doesn't run on 3.11.

## 17.12.26 - Construction issue

| Transmittal | What | Uploaded | Set |
|---|---|---|---|
| Architect | Corridor ceilings and wall panels | 5 (Site A 2, Site B 3) | `TX 17.12.26 \| Architectural` |
| Structural engineer | Site B full structural set, For Construction | 23 | `TX 17.12.26 \| Structural IFC` |
| Structural engineer | Site A full structural set, For Construction | 22 | `TX 17.12.26 \| Structural IFC` |

- **Rev clash:** all 5 architectural sheets were Rev 1 again, with different content.
- **Revision style changed:** structural went from letters to `01`. Check that Procore shows 01 as the current revision.
- **Upload interrupted:** the computer restarted after the first 10 Site A structural sheets. We read Procore to see what had arrived and sent only the other 12. All 22 are in, with no duplicates.
- **Wrong sheet number:** for one Site B sheet, Aconex said "Sheet 1" and the title block said "Sheet 2". We used the title block.
- **Current Set:** architectural and structural folders brought up to date for both sites, old files moved to Superseded by date. Same-name reissues replaced the old file instead of being skipped as "same rev". This was done outside the `current` command (see Known gaps).

## 16.12.26

- Structural engineer: 5 Site A sheets. Set `TX 16.12.26 | Structural`.
- Structural engineer: 12 Site B sheets, in two batches. Set `TX 16.12.26 | Structural`.
- **Missed transmittal caught:** architect (door and window schedules, issued 09.12.26) had been downloaded on 13.12.26 but not uploaded. Found by checking every transmittal against Procore. 4 sheets uploaded, set `TX 09.12.26 | Architectural`. All 4 were rev clashes.

## 15.12.26

- Structural engineer: 11 Site A sheets, in two batches. Set `TX 15.12.26 | Structural`. Marked For Information, not For Construction.

## 13.12.26

- Aconex download only: 25 new mails, 548 attachments. Nothing uploaded.

## 08.12.26

- Architect: exterior finishes, interior finishes and wall section details: 2 sheets each, one per site. Set `TX 08.12.26 | Architectural`.
- **Rev clash found:** all 6 were changed drawings still marked Rev 1, the same as the 03.12.26 issue. From here on, files are compared by content and date as well as revision.

## 04.12.26 - File naming fix

- Uploaded the 03.12.26 pack: 119 sheets (Site A architectural 51, Site B architectural 52, Site B civil 16).
- **What went wrong:** the tool let Procore read the number, revision and title from the file name (`NUMBER_REV_TITLE`). That worked for letter revisions. This pack used numbers, so Procore put `1_` at the front of every title and guessed the next letter, D, as the revision.
- **What we did:** deleted the faulty review batches and tested one sheet. Then we uploaded the other 30 Site A and 52 Site B architectural sheets again. 20 Site A sheets had already been corrected by hand, and the civil set (Rev C) had read correctly.
- **Fixes in `procore_push.py`:**
  - Sends the revision and title itself, and adds to the existing drawing when there is one.
  - Sets the drawing date to the transmittal date, because Procore requires one. Change it in review if the title block differs.
  - New `--set-suffix` option adds words to the set name, for example `IFC`.
- **Not a fault:** "0 of 10 confirmed" is normal, because uploads go in batches of 10. Set dates showing US style (12/03/26) is a Procore setting.

## 30.11.26

- Site B civil Rev B: 16 sheets, in two batches. They came by Aconex mail, not transmittal, so the set name says "(mail)" instead of "TX".

## 20.11.26 - Aconex download fix

- Sketches and screenshots pasted into a mail were silently dropped. They are now saved as `inline-01.png` and so on. Small logos are still ignored.

## 18.11.26 - Aconex download fix

- A dropped connection used to stop the download. It now retries 3 times. A mail with a failed attachment is tried again on the next run.

## 06.11.26 - Version 0.2

- 29.10.26 services issue: the log records 21 Site B sheets (electrical 9, fire 5, hydraulic 7). The rest of the 54-sheet issue is not in the log.
- First documents run: 101 consultant documents into both Procore projects, sorted into folders.
- Version 2 plan and verify commands, unit tests, technical design, runbook, setup guide and one-page summary.
- `register` command: reads the Aconex register export directly.
- Site names matched on whole words only. Before this, part of another word could match.

## 01.11.26

- First Aconex mail download script, read-only.

## 12.10.26 to 29.10.26 - Version 0.1

- Scripts to rename drawings, build the upload folders and keep the local Current Set up to date.
- Loaded the starting set of 251 sheets, then the structural issue of 16.10.26.

## Known gaps

- `aconex_mail.py current` skips a drawing if a file with the same name is already there, so it **misses same-rev reissues**. Until that is changed, compare the files and replace by hand, moving the old one to Superseded.
- `procore_push.py` writes its log only at the end. If it is interrupted there is no log, so check Procore before running again.
- Building the upload folder from a transmittal is done by Claude each time, following `docs/RUNBOOK.md`. There is no single command for it.
- The schedule and the "watch for arrivals" options are not set up yet.
- Review, Confirm and Publish are manual. We found no Procore API for them.
