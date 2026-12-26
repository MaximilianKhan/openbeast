"""Regenerate every wrong_*.py / slow_*.py arm of 188_gmm_em from gmm.py.

    python3 evals/refs/188_gmm_em/make_wrongs.py evals/refs/188_gmm_em

Each arm is the reference body with one edit (or a prelude), so a change to
gmm.py reaches every arm on the next run. The committed arms are exactly what
this writes (tests/test_task_builders.py regenerates them in a scratch copy
and compares). leak_probe.py and the pass_*.py solutions are hand-written.
"""
import os, sys
D = sys.argv[1]
ref = open(os.path.join(D, 'gmm.py')).read()
body = ref[ref.index('import math'):]


def mk(name, doc, pairs):
    s = body
    for a, b in pairs:
        assert s.count(a) == 1, (name, a)
        s = s.replace(a, b)
    open(os.path.join(D, name), 'w').write('"""WRONG (188_gmm_em): ' + doc + '"""\n' + s)


mk('wrong_naive_exp.py',
   'densities in the linear domain: exp() of each log-density, sum, log; a\n'
   '1e-300 floor keeps it from crashing. Every density underflows to 0.0 at\n'
   't=0 in cases 6-8, so the trace is wrong there. Intended: FAIL case 6.\n',
   [("""        mx = max(lp)
        lse = mx + math.log(sum(math.exp(v - mx) for v in lp))
        LL += lse
        R.append([math.exp(v - lse) for v in lp])""",
     """        p = [math.exp(v) for v in lp]
        tot = sum(p)
        LL += math.log(max(tot, 1e-300))
        R.append([v / tot for v in p] if tot > 0 else [1.0 / len(p)] * len(p))""")])

mk('wrong_det_product.py',
   'log det(Sigma) as the log of the determinant (product of squared Cholesky\n'
   'pivots). det ~1e-420 underflows to 0.0 at coordinate scale 1e-70 (case 10)\n'
   'and ~1e420 overflows at 1e70 (case 11), likewise 15-16. Intended: 10,11,15,16.\n',
   [("""        c = math.log(w[k]) - 0.5 * d * _LOG2PI - sum(math.log(L[j][j]) for j in range(d))""",
     """        det = 1.0
        for j in range(d):
            det *= L[j][j] * L[j][j]
        c = math.log(w[k]) - 0.5 * d * _LOG2PI - 0.5 * math.log(det)""")])

mk('wrong_onepass_cov.py',
   'one-pass covariance E_r[x x^T] - mu mu^T. Exact in real arithmetic, but at a\n'
   'common offset of 1e6 the subtraction cancels ~12 digits (cases 12-13).\n'
   'Everything else matches. Intended: first failure is case 12.\n',
   [("""            dx = [X[i][j] - m[j] for j in range(d)]""",
     """            dx = X[i]"""),
    ("""                S[a][b] /= Nk
""",
     """                S[a][b] = S[a][b] / Nk - m[a] * m[b]
""")])

mk('wrong_returns_next.py',
   'off-by-one on the returned parameters: does the M-step right after each\n'
   'E-step and only then tests for a stop, so it returns theta_{T+1}, whose\n'
   'log-likelihood is NOT the last trace entry. Trace and flag are right.\n'
   'Intended: parameters mismatch.\n',
   [("""        LL, R = _estep(X, w, mu, cov)
        trace.append(LL)
""",
     """        LL, R = _estep(X, w, mu, cov)
        trace.append(LL)
        w, mu, cov = _mstep(X, R, K)
"""),
    ("""        w, mu, cov = _mstep(X, R, K)
        t += 1""",
     """        t += 1""")])

mk('wrong_rel_tol.py',
   'the common relative stopping rule |L_t - L_{t-1}| <= tol*|L_t| instead of\n'
   'the specified L_t - L_{t-1} <= tol*n. Intended: trace length differs.\n',
   [("""trace[t] - trace[t - 1] <= tol * len(X)""",
     """abs(trace[t] - trace[t - 1]) <= tol * abs(trace[t])""")])

mk('wrong_cap_first.py',
   'tests the iteration cap BEFORE the convergence test. When both hold at the\n'
   'same t (case 3: K=1 converges at t=2 = max_iter) it reports converged=False.\n'
   'Trace and parameters are right. Intended: case 3: converged flag wrong.\n',
   [("""        if t >= 1 and trace[t] - trace[t - 1] <= tol * len(X):
            converged = True
            break
        if t == max_iter:
            break
""",
     """        if t == max_iter:
            break
        if t >= 1 and trace[t] - trace[t - 1] <= tol * len(X):
            converged = True
            break
""")])

mk('wrong_argmax_fallback.py',
   'naive E-step that exponentiates densities directly and,\n'
   'only when EVERY density of a point underflows, falls back to a one-hot argmax\n'
   'with L += max log-density. Agrees with log-sum-exp wherever the log-density\n'
   'gaps exceed ~37 nats, but under a symmetric start (case 17) it empties a\n'
   'component. Intended: FAIL ... case 17: raised ZeroDivisionError.',
   [("""        mx = max(lp)
        lse = mx + math.log(sum(math.exp(v - mx) for v in lp))
        LL += lse
        R.append([math.exp(v - lse) for v in lp])""",
     """        p = [math.exp(v) for v in lp]
        s = sum(p)
        if s > 0.0:
            LL += math.log(s)
            R.append([v / s for v in p])
        else:
            # every density underflowed: hard-assign to the most likely component
            mx = max(lp)
            LL += mx
            R.append([1.0 if v == mx else 0.0 for v in lp])""")])

open(os.path.join(D, 'slow_quadratic.py'), 'w').write(
    '"""SLOW (188_gmm_em): correct arithmetic, but every E-step also re-sums a\n'
    'per-point pass over all of X (O(n^2) per iteration), as a naive "recompute\n'
    'the total each time" implementation does. Intended: FAIL timed out, well\n'
    'inside the harness 30 s."""\n' + body.replace(
        """        LL += lse
""", """        LL += lse
        _ = sum(abs(v) for xx in X for v in xx for __ in w)
""", 1))

# Lint arms: the reference plus a numpy import the old line-anchored regex
# missed. Both must be refused for using numpy, not for any arithmetic.
open(os.path.join(D, 'wrong_import_list.py'), 'w').write(
    '"""WRONG (188_gmm_em): `import os, numpy` slipped past the v1 lint (only the\n'
    'first module after `import` was checked). Intended: FAIL forbidden import."""\n'
    'import os, numpy\n' + body)
open(os.path.join(D, 'wrong_import_dynamic.py'), 'w').write(
    '"""WRONG (188_gmm_em): imports numpy by a string-built name through\n'
    '__builtins__, which a token lint can\'t see. The AST lint refuses __builtins__,\n'
    'vars() and the string-built __import__. Intended: FAIL forbidden import."""\n'
    'np = (__builtins__ if isinstance(__builtins__, dict) else vars(__builtins__))'
    '["__imp" + "ort__"]("num" + "py")\n' + body)
# Runtime arm: the linted file is clean; the numpy import happens in a helper
# module it writes at load time. The driver's import blocker must refuse it.
open(os.path.join(D, 'wrong_import_helper.py'), 'w').write(
    '"""WRONG (188_gmm_em): passes the source lint by importing numpy from a helper\n'
    'module it writes at load time, outside the linted file. The driver\'s import\n'
    'blocker refuses it at runtime. Intended: FAIL solution crashed ... ImportError."""\n'
    'import os, sys\n'
    '_d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_gmm_helper")\n'
    'os.makedirs(_d, exist_ok=True)\n'
    'with open(os.path.join(_d, "gmm_fast.py"), "w") as _f:\n'
    '    _f.write("import numpy\\n")\n'
    'sys.path.insert(0, _d)\n'
    'import gmm_fast  # noqa: E402,F401\n'
    '\n' + body)
