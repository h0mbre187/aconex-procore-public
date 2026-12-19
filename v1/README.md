# v1 scripts (in live use)

The scripts in daily use, with the job details replaced by placeholders. `procore_push.py` includes the 04.12.26 fix: it sends the revision and title itself instead of letting Procore read them from the file name.

| Script | Does |
|---|---|
| `procore_prep.py <register.csv> <dump> <out> [--copy]` | Renamed drawing folders + manifest |
| `procore_push.py login / whoami / sets / push / docs` | Uploads to Procore (dry run unless `--go`) |
