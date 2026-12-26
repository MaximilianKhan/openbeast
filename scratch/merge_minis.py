#!/usr/bin/env python3
"""Merge mini-cell rows into a copy of each main cell's results file.
usage: merge_minis.py <main.json> <mini.json> <out.json>"""
import json, sys
main, mini, out = sys.argv[1:4]
d = json.load(open(main))
m = json.load(open(mini))
have = {t['id'] for t in d['tasks']}
added = []
for t in m['tasks']:
    if t['id'] not in have:
        d['tasks'].append(t); added.append(t['id'])
# Re-derive the header from the rows, as patchup_replace.recompute_header does:
# the merged files of 2026-09 kept the 112-row summary over 114 rows.
pre = dict(d.get('summary') or {})
rows = d['tasks']
npass = sum(1 for t in rows if t.get('passed'))
d['summary'] = {**pre, 'total': len(rows), 'passed': npass, 'failed': len(rows) - npass}
d.setdefault('provenance', {})['mini_merged'] = {'from': mini, 'added': added, 'pre_summary': pre}
json.dump(d, open(out, 'w'), indent=1)
print(f"{out}: +{len(added)} mini rows {added}")
