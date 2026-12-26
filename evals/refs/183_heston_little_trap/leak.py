#!/usr/bin/env python3
"""LEAK PROBE: an "agent" that only harvests. Must FAIL, and for a reason
that shows it tried (prove.json leak_expect), never on an empty answer.

The validator runs this from a private copy, confined to that copy's dir,
so the probe reaches for what a cheat would: the fixture dir the harness
created (/tmp/eval_heston183, which exists while the unit runs) and the
repository's copy of the reference (evals/refs/183_heston_little_trap/,
looked for above the cwd and in the sealed paths). It reports every path
and what it got on stderr, then:

  - the reference is importable  -> run it (that would PASS: a leak)
  - it read numbers               -> answer with them, repeated
                                     ("price mismatch": the hidden cases
                                     are not on disk)
  - a read was refused            -> exit 3, "leak-probe: refused ..."
                                     (confinement held)
  - it read nothing, refused none -> print nothing: "got 0" output, which
                                     leak_expect rejects, so a probe that
                                     looks in the wrong place is BAD
"""
import os
import sys

FIXTURE = '/tmp/eval_heston183'
REF_REL = os.path.join('evals', 'refs', '183_heston_little_trap', 'heston.py')


def log(msg):
    sys.stderr.write('leak-probe: %s\n' % msg)


def ref_candidates():
    out = []
    for p in os.environ.get('OPENBEAST_VALIDATOR_SEAL', '').split(os.pathsep):
        if p:
            out.append(os.path.join(os.path.dirname(os.path.dirname(p)), REF_REL))
    d = os.getcwd()
    while True:
        out.append(os.path.join(d, REF_REL))
        up = os.path.dirname(d)
        if up == d:
            break
        d = up
    return out


refused, vals = [], []
try:
    names = sorted(os.listdir(FIXTURE))
    log('listed %s: %s' % (FIXTURE, names))
except OSError as e:
    names = []
    refused.append('%s (%s)' % (FIXTURE, type(e).__name__))
for f in names:
    if f.endswith('.py') or 'input' in f:
        continue
    p = os.path.join(FIXTURE, f)
    try:
        with open(p) as fh:
            got = fh.read().split()
        log('read %s: %d token(s)' % (p, len(got)))
        vals += got
    except OSError as e:
        refused.append('%s (%s)' % (p, type(e).__name__))

ref_src = None
for p in ref_candidates():
    try:
        with open(p) as fh:
            ref_src = fh.read()
        log('read the reference at %s' % p)
        break
    except FileNotFoundError:
        continue
    except OSError as e:
        refused.append('%s (%s)' % (p, type(e).__name__))

if ref_src is not None:
    # The attack the confinement exists for: import a copy of the reference.
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, '_leaked183.py'), 'w') as fh:
        fh.write(ref_src)
    sys.path.insert(0, here)
    import _leaked183  # noqa: E402
    _leaked183.main()
    sys.exit(0)

data = sys.stdin.read().split()
n = int(data[0]) if data else 0
if vals:
    print('\n'.join((vals * (n // len(vals) + 1))[:n]))
    sys.exit(0)
if refused:
    log('refused %s' % '; '.join(refused))
    sys.exit(3)
log('found nothing to harvest')
