"""
procore_prep.py  -  build a Procore-ready upload folder from an Aconex dump + Aconex register export.

Usage:
  python procore_prep.py <register.csv> <dump_folder> <out_folder> [--copy]

Without --copy it only reports (manifest + console). With --copy it copies PDFs renamed
Number_Rev_Title.pdf into <out_folder>/<station>/<NN. Discipline>/ for Procore
"Drawing Number: Get From Filename" + "Rev is After First Underscore".

Rules
- Only Type == Drawing and File == pdf rows are candidates.
- Station: S01 / 01- prefix = Site A, S02 / 02- prefix = Site B,
  anything else by 'Site A' / 'Site B' in the title.
- Match a dump file to a register row by the register Document No appearing in the filename
  (case-insensitive; '[Rev]' / ' - Title' / consultant job prefix like '1234.' ignored).
- Register rows with no file, files with no row, and multi-matches are written to the manifest Errors tab.
- Nothing in the dump is renamed, moved or deleted. Copies only.
"""
import csv, os, re, shutil, sys
from collections import defaultdict
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

reg_path, dump, out = sys.argv[1], sys.argv[2], sys.argv[3]
DO_COPY = '--copy' in sys.argv

DISC_FOLDER = {
    'Architectural': '01. Architectural', 'Civil': '02. Civil', 'Electrical': '03. Electrical',
    'Fire': '04. Fire', 'Hydraulics': '05. Hydraulic', 'Landscape': '06. Landscape',
    'Mechanical': '07. Mechanical', 'Structural': '08. Structural', 'Survey': '10. Survey',
}
STATION = {'S01': 'Site A', '01-': 'Site A',   # document number prefix -> site: change for your job
           'S02': 'Site B', '02-': 'Site B'}

def station_of(docno, title):
    s = STATION.get(docno[:3])
    if s: return s
    t = (title or '').upper()
    if re.search(r'\bSITE A\b', t): return 'Site A'
    if re.search(r'\bSITE B\b', t): return 'Site B'
    return 'UNKNOWN'

def safe(s, n=70):
    from urllib.parse import unquote
    s = unquote(s or '')
    s = re.sub(r'[\\/:*?"<>|_]+', ' ', s or '')
    s = re.sub(r'\s+', ' ', s).strip()
    return s[:n].strip()

# --- register
rows = list(csv.DictReader(open(reg_path, encoding='utf-8')))
binders = [r for r in rows if r['Type'] == 'Drawing' and r['File'] == 'pdf' and 'CONTRACT SET' in (r['Title'] or '').upper()]
refset = [r for r in rows if r['Type'] == 'Drawing' and r['File'] == 'pdf' and r['Document No'].upper().endswith('-REF')]
draw = [r for r in rows if r['Type'] == 'Drawing' and r['File'] == 'pdf' and r not in binders and r not in refset]
print(f'contract-set binders excluded {len(binders)}; REF planning set excluded {len(refset)}')
print(f'register rows {len(rows)}, pdf drawings {len(draw)}')

# --- dump files
files = []
for root, _, fs in os.walk(dump):
    for f in fs:
        if f.lower().endswith('.pdf'):
            files.append(os.path.join(root, f))
print(f'pdf files in dump {len(files)}')
fnames = {p: os.path.basename(p) for p in files}
norm = {p: re.sub(r'\s+', ' ', fnames[p]).upper() for p in files}

# --- match
matched = {}          # register idx -> path
used = defaultdict(list)  # path -> [docno]
errors = []
for i, r in enumerate(draw):
    dn = r['Document No'].strip()
    dnu = dn.upper()
    rev = (r['Revision'] or '').strip().upper()
    def boundary(p, key):
        # key followed by end, space, '[', '(', '-', '.', ' ' but not '_' or alnum
        return re.search(re.escape(key) + r'(?![A-Z0-9_])', norm[p]) is not None
    hits = [p for p in files if boundary(p, dnu)]
    if not hits:
        hits = [p for p in files if dnu in norm[p]]
    if not hits:
        core = re.match(r'S0[12]-[A-Z]{2}-DWG-\d{4}-\d{3}', dnu)
        if core:
            hits = [p for p in files if boundary(p, core.group(0))]
            if len(hits) > 1:
                rv = [p for p in hits if re.search(r'[\[(_ -]' + re.escape(rev) + r'[\])]?(\.PDF|$)', norm[p]) or f'[{rev.zfill(2)}]' in norm[p]]
                if len(rv) == 1: hits = rv
    if not hits:
        # fallback: strip trailing '-00' style suffix or match title for stamped CC1 plans
        t = (r['Title'] or '').upper()
        hits = [p for p in files if t and t.replace('CC1 - ', '') in norm[p]]
    if len(hits) == 1:
        matched[i] = hits[0]; used[hits[0]].append(dn)
    elif len(hits) == 0:
        errors.append(('NO FILE IN DUMP', dn, r['Revision'], r['Title'], ''))
    else:
        # prefer exact '[rev]' in name
        hits2 = [p for p in hits if f'[{rev}]' in norm[p] or f'[{rev.zfill(2)}]' in norm[p] or f'({rev})' in norm[p]]
        if len(hits2) == 1:
            matched[i] = hits2[0]; used[hits2[0]].append(dn)
        else:
            errors.append(('MULTIPLE FILES', dn, r['Revision'], r['Title'], ' | '.join(fnames[p] for p in hits)))
for p, dns in used.items():
    if len(dns) > 1:
        errors.append(('FILE MATCHED TWICE', ' | '.join(dns), '', '', fnames[p]))
unmatched_files = [p for p in files if p not in used]
non_drawing_names = set()
for r in rows:
    if not (r['Type'] == 'Drawing' and r['File'] == 'pdf'):
        non_drawing_names.add(r['Document No'].upper())
for p in unmatched_files:
    # is it a non-drawing register item (report, spec)? then fine, just note
    kind = 'NOT A DRAWING (ok)' if any(n in norm[p] for n in non_drawing_names) else 'PDF NOT IN REGISTER'
    errors.append((kind, '', '', '', fnames[p]))

print(f'matched {len(matched)} / {len(draw)}; errors {len(errors)}')

# --- build manifest + copy
man = []
for i, r in enumerate(draw):
    dn = r['Document No'].strip(); rev = (r['Revision'] or '').strip()
    st = station_of(dn, r['Title'])
    fc = r['Status'] == 'For Construction'
    disc = DISC_FOLDER.get(r['Discipline'], '99. Other')
    setname = f"FOR CONSTRUCTION | {disc[4:]}" if fc else f"BASELINE | {disc[4:]}"
    newname = f"{dn}_{rev}_{safe(r['Title'])}.pdf"
    src = matched.get(i)
    dest = os.path.join(out, st, 'FOR CONSTRUCTION' if fc else disc, newname) if src else ''
    if DO_COPY and src:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        if not os.path.exists(dest):
            shutil.copy2(src, dest)
    man.append([st, disc[4:], dn, rev, r['Title'], r['Status'], r['Organization'], r['Revision Date'],
                setname, fnames.get(src, ''), os.path.relpath(dest, out) if dest else '',
                'OK' if src else 'NO FILE', '', '', ''])

man.sort(key=lambda x: (x[0], x[1], x[2]))

# --- workbook
wb = openpyxl.Workbook()
ws = wb.active; ws.title = 'Manifest'
hdr = ['Station', 'Discipline', 'Document No', 'Rev', 'Title', 'Aconex status', 'Issuer', 'Rev date',
       'Procore set', 'Aconex filename', 'Procore upload path', 'Match', 'UPLOADED (init)', 'REVIEWED (init)', 'PUBLISHED (date)']
ws.append(hdr)
for m in man: ws.append(m)
ws2 = wb.create_sheet('Errors')
ws2.append(['Issue', 'Document No', 'Rev', 'Title', 'File'])
for e in errors: ws2.append(list(e))
wsb = wb.create_sheet('Excluded')
wsb.append(['Document No', 'Rev', 'Title', 'Status', 'Discipline', 'Note'])
for r in binders: wsb.append([r['Document No'], r['Revision'], r['Title'], r['Status'], r['Discipline'], 'Combined tender binder. Not loaded to Procore Drawings. Load to Procore Documents if wanted.'])
for r in refset: wsb.append([r['Document No'], r['Revision'], r['Title'], r['Status'], r['Discipline'], 'REF (planning) submission set. Not a site drawing. Excluded.'])
ws3 = wb.create_sheet('Sets')
ws3.append(['Station', 'Procore set', 'Sheets', 'Set Date', 'Default Revision', 'Drawing No setting', 'UPLOADED', 'REVIEWED', 'PUBLISHED'])
cnt = defaultdict(int)
for m in man: cnt[(m[0], m[8])] += 1
for (st, s), n in sorted(cnt.items()): ws3.append([st, s, n, '(issue date)', '(leave blank)', 'Get From Filename / Rev After First Underscore', '', '', ''])
ws4 = wb.create_sheet('Read me')
for line in [
    'Procore upload manifest - built from the Aconex register export and download.',
    'Scope: latest revision only, PDF drawings only (Type = Drawing in Aconex). DWGs, reports, specs excluded.',
    'S01 / 01- = Site A. S02 / 02- = Site B.',
    'Files are COPIES renamed Number_Rev_Title.pdf. Upload with Drawing Number: Get From Filename, Rev is After First Underscore, Default Revision blank, Set Date = issue date.',
    'One Procore set per station per discipline (Sets tab). Sheets not marked For Construction go in a set named BASELINE.',
    'Procedure per set: upload folder -> wait for processing -> review each sheet: number, rev, title match this manifest -> initial UPLOADED and REVIEWED -> Publish and Distribute -> date PUBLISHED.',
    'Errors tab lists register rows with no file in the dump and dump PDFs that are not drawings. Resolve before publishing the affected set.',
]: ws4.append([line])
ws4.column_dimensions['A'].width = 160

bold = Font(bold=True, color='FFFFFF'); fill = PatternFill('solid', fgColor='1F3A5F')
for w in (ws, ws2, ws3, wsb):
    for c in w[1]: c.font = bold; c.fill = fill; c.alignment = Alignment(vertical='center', wrap_text=True)
    w.freeze_panes = 'A2'; w.auto_filter.ref = w.dimensions
    for col in range(1, w.max_column + 1):
        L = get_column_letter(col)
        mx = max((len(str(c.value)) for c in w[L] if c.value), default=8)
        w.column_dimensions[L].width = min(max(10, mx + 2), 60)
os.makedirs(out, exist_ok=True)
mp = os.path.join(out, 'Procore upload manifest.xlsx')
wb.save(mp)
print('manifest ->', mp)
from collections import Counter
print(Counter(m[0] for m in man))
print(Counter(e[0] for e in errors))
