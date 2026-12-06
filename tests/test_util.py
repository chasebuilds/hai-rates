from datetime import date

import pytest

from hai_rates.util import interval, iso, num, pct


@pytest.mark.parametrize("x,nd,want", [(1.2345, 2, "1.23"), (0, 2, "0.00"), (None, 2, "-"),
                                       (1234.5, 1, "1,234.5"), (2, 0, "2"), (0.005, 2, "0.01")])
def test_num(x, nd, want):
    assert num(x, nd) == want


@pytest.mark.parametrize("x,nd,want", [(0.1234, 1, "12.3%"), (1, 0, "100%"), (None, 1, "-"),
                                       (0, 1, "0.0%")])
def test_pct(x, nd, want):
    assert pct(x, nd) == want


def test_iso():
    assert iso(date(2026, 1, 5)) == "2026-01-05" and iso(None) == ""


@pytest.mark.parametrize("lo,hi,want", [(0.5, 2.25, "0.50 to 2.25"), (None, 1.0, "-"),
                                        (1.0, None, "-"), (0, 3.689, "0.00 to 3.69")])
def test_interval(lo, hi, want):
    assert interval(lo, hi) == want
