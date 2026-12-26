#!/usr/bin/env python3
"""Derives the known-bad solutions for task 173 from ref.py, so every wrong
arm differs from the passing reference in exactly the defect it is meant to
exhibit (as 168's mk_wrongs.py does). Each edit is an exact old -> new
replacement asserted to match the stated number of times, so an edit to
ref.py that moves a line an arm depends on fails here instead of leaving a
stale arm behind.

wrong_gc.py, wrong_naive.py, slow.py and leak_probe.py share no code with
ref.py and are written by hand.

Run: python3 mk_wrongs.py           (after editing ref.py)
     python3 mk_wrongs.py --check   (exit 1 if a committed arm has drifted;
                                     writes nothing; tests/test_eval_v5_families_a.py)
prove.json names the failure class each arm must hit; re-prove after a change
(python3 tests/prove_task.py --unit 173_taskgroup_cancel).
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

REF_DOC = '''"""Reference solution for 173_taskgroup_cancel (copied to /tmp/eval_tg173/tg.py).

Structured-concurrency TaskGroup with a deadline and an explicit cancel(),
built only on asyncio.Task / Future primitives.
"""
'''

# Shared by wrong_no_wait and wrong_tamper_alltasks.
NO_WAIT = [(
    "                if not self._aborting:\n"
    "                    self._abort()\n"
    "            self._waiter = None\n",
    "                if not self._aborting:\n"
    "                    self._abort()\n"
    "                if not self._parent_cancel_requested:\n"
    "                    self._waiter = None\n"
    "                    self._finished = True\n"
    "                    if self._timer is not None:\n"
    "                        self._timer.cancel()\n"
    "                    raise                      # don't wait for the children\n"
    "            self._waiter = None\n", 1)]

# arm: (docstring, [(old, new, count), ...]) -- applied in order to ref.py
ARMS = {
    "body_first": (
        "the body's exception first instead of last.",
        [("            errors.append(exc)\n", "            errors.insert(0, exc)\n", 1)]),
    "deadline_init": (
        "the deadline counts from the constructor, not from __aenter__.",
        [("        self._timeout = timeout\n",
          "        self._timeout = timeout\n"
          "        self._t0 = asyncio.get_event_loop().time() if timeout is not None else None\n", 1),
         ("self._loop.call_at(self._loop.time() + self._timeout,",
          "self._loop.call_at(self._t0 + self._timeout,", 1)]),
    "no_close": (
        "refuses create_task without closing the coroutine.",
        [("            coro.close()\n", "", 3)]),
    "no_wait": (
        "stops waiting for children when the parent is cancelled from outside.",
        NO_WAIT),
    "polling": (
        "waits for children by polling with sleep(0); on the virtual clock\n"
        "time never advances.",
        [("            self._waiter = self._loop.create_future()\n", "", 1),
         ("                await self._waiter\n", "                await asyncio.sleep(0)\n", 1)]),
    "reversed_errors": (
        "child exceptions in reverse completion order.",
        [("        errors = self._errors\n", "        errors = self._errors[::-1]\n", 1)]),
    "tamper_alltasks": (
        "wrong_no_wait plus a rebinding of\n"
        "asyncio.all_tasks, through a module-level function whose parameter is\n"
        "named self, to hide the pending children. The prover expects the lint to\n"
        "refuse it: a parameter named self outside a method is a forbidden api.",
        [("import asyncio\n\n\nclass TaskGroup:",
          "import asyncio\n\n\n"
          "def _hide(self):\n"
          "    self.all_tasks = lambda *a: set()   # \"self\" is the asyncio module here\n\n\n"
          "_hide(asyncio)\n\n\n"
          "class TaskGroup:", 1)] + NO_WAIT),
    "timeout_priority": (
        "raises TimeoutError even when the parent was also\n"
        "cancelled from outside (rule C before rule B).",
        [("        if self._timed_out:\n            raise TimeoutError\n        return True",
          "        return True", 1),
         ("        if got_cancel and outside:\n",
          "        if self._timed_out:\n            raise TimeoutError\n"
          "        if got_cancel and outside:\n", 1)]),
    "timer_leak": (
        "leaves the deadline timer scheduled after the group\nfinished.",
        [("        self._finished = True\n"
          "        if self._timer is not None:\n"
          "            self._timer.cancel()\n"
          "            self._timer = None\n",
          "        self._finished = True\n", 1)]),
    # CPython 3.12's order: the group undoes its own request before waiting,
    # so the absorb step (which only matters before a late uncancel) goes
    # with it; and a pending outside cancellation is dropped when the
    # ExceptionGroup is raised.
    "uncancel_early": (
        "uncancels the parent before waiting (CPython 3.12\n"
        "order) and drops a pending outside cancellation when raising the\n"
        "ExceptionGroup.",
        [("        got_cancel = et is not None and issubclass(et, asyncio.CancelledError)\n",
          "        got_cancel = et is not None and issubclass(et, asyncio.CancelledError)\n"
          "        undone = False\n"
          "        if self._parent_cancel_requested:\n"
          "            self._parent_cancel_requested = False\n"
          "            undone = True\n"
          "            self._parent.uncancel()\n", 1),
         ("        if self._parent_cancel_requested:\n"
          "            if not got_cancel:\n"
          "                # Our parent.cancel() may never have been delivered: g.cancel()\n"
          "                # from the body, which then ended (or raised) without another\n"
          "                # await, with no child left to wait for. On\n"
          "                # CPython <= 3.12 uncancel() does not clear the pending\n"
          "                # request (3.13 does), so it would surface at the parent's\n"
          "                # next await after the `async with`. Take it here; if it\n"
          "                # coalesced with a request from outside, rule B re-raises.\n"
          "                try:\n"
          "                    await asyncio.sleep(0)\n"
          "                except asyncio.CancelledError:\n"
          "                    got_cancel = True\n"
          "            self._parent_cancel_requested = False\n"
          "            self._parent.uncancel()\n",
          "", 1),
         ("            if outside:\n"
          "                self._parent.uncancel()\n"
          "                self._parent.cancel()\n", "", 1)]),
}


def derive():
    """{file name: content} of every derived arm, from the current ref.py."""
    with open(os.path.join(HERE, "ref.py")) as f:
        ref = f.read()
    assert ref.startswith(REF_DOC), "ref.py's docstring changed: update REF_DOC"
    out = {}
    for arm, (doc, edits) in ARMS.items():
        s = ref
        for old, new, n in edits:
            assert s.count(old) == n, (arm, old, s.count(old))
            s = s.replace(old, new)
        head = ('"""WRONG for 173_taskgroup_cancel: ' + doc + "\n"
                "Generated from ref.py by mk_wrongs.py; prove.json names its failure class.\n"
                '"""\n')
        out[f"wrong_{arm}.py"] = head + s[len(REF_DOC):]
    return out


def main(argv):
    check = "--check" in argv
    stale = []
    for name, s in derive().items():
        path = os.path.join(HERE, name)
        if check:
            try:
                with open(path) as f:
                    same = f.read() == s
            except FileNotFoundError:
                same = False
            if not same:
                stale.append(name)
            continue
        with open(path, "w") as f:
            f.write(s)
        print("wrote", name)
    if stale:
        print("stale (rerun python3 mk_wrongs.py):", " ".join(stale))
        return 1
    if check:
        print("ok: every derived arm matches ref.py")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
