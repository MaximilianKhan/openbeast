"""Additional v5 method checks for 124_rkf45, used for historical regrades too.

The validator calls this with the already-imported solution. Test only the
public interface. No stage names, internal call counts or exact solver trace
are required. Inputs are separated from acceptance thresholds.
"""


def verify_rkf45(rkf):
    import math

    # Exact outputs on y' = t + y, from (0, 1) with h = 1/4.
    # y4 = 210551/159744, y5 = 16844051/12779520.
    def f(t, y):
        return t + y

    y5 = 16844051 / 12779520
    err = 29 / 12779520
    accepted = rkf(f, t0=0.0, y0=1.0, t_end=0.25, tol=1e-4, h_init=0.25)
    assert len(accepted) == 2, "a step below tolerance must be accepted"
    for (t, y), (target_t, target_y) in zip(accepted, [(0., 1.), (.25, y5)]):
        assert (math.isclose(t, target_t, rel_tol=0., abs_tol=1e-11)
                and math.isclose(y, target_y, rel_tol=0., abs_tol=1e-11)), (
                    "wrong RKF45 fifth-order step")
    # The same first attempt at a smaller tolerance must be rejected.
    # Its first retry is comfortably inside tolerance.
    retry = rkf(f, t0=0.0, y0=1.0, t_end=0.25, tol=1e-7, h_init=0.25)
    h = 0.9 * 0.25 * (1e-7 / err) ** 0.2
    assert len(retry) >= 3 and math.isclose(retry[1][0], h, rel_tol=1e-7), (
        "wrong retry step")
    # Exact zero slope and binary fractions avoid roundoff in the growth test.
    flat = rkf(lambda t, y: 0., t0=0., y0=1., t_end=1., tol=1e-8, h_init=0.125)
    assert [p[0] for p in flat] == [0., 0.125, 0.75, 1.], "wrong zero-error growth"
    assert all(p[1] == 1. for p in flat), "changed constant solution"
