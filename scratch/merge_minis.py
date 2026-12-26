#!/usr/bin/env python3
"""Merge mini-cell rows into a copy of each main cell's results file.
usage: merge_minis.py <main.json> <mini.json> <out.json>"""
import json, os, sys
main, mini, out = sys.argv[1:4]
d = json.load(open(main))
m = json.load(open(mini))
have = {t['id'] for t in d['tasks']}
added = []
for t in m['tasks']:
    if t['id'] not in have:
        d['tasks'].append(t); added.append(t['id'])
# Re-derive the header from the rows (summary, and the fast_suite block when
# the file has one) with patchup_replace.recompute_header: the merged files of
# 2026-09 kept the 112-row summary over 114 rows.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from patchup_replace import recompute_header  # noqa: E402
pre = dict(d.get('summary') or {})
recompute_header(d)
d.setdefault('provenance', {})['mini_merged'] = {'from': mini, 'added': added, 'pre_summary': pre}
json.dump(d, open(out, 'w'), indent=1)
print(f"{out}: +{len(added)} mini rows {added}")
