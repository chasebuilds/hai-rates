"""Poisson and gamma numerics against published values and independent sums."""

import math

import pytest

from hai_rates.stats import (
    chi2_cdf,
    chi2_ppf,
    gamma_p,
    gamma_ppf,
    gamma_q,
    mean,
    median,
    poisson_cdf,
    poisson_ci,
    poisson_exact_ci,
    poisson_midp_ci,
    poisson_pmf,
)


@pytest.mark.parametrize("p,df,want", [
    (0.95, 1, 3.841458820694124), (0.95, 2, 5.991464547107979), (0.95, 3, 7.814727903251179),
    (0.95, 5, 11.070497693516351), (0.95, 10, 18.307038053275146),
    (0.95, 20, 31.410432844230918), (0.975, 1, 5.023886187314), (0.975, 2, 7.377758908227871),
    (0.975, 10, 20.48317735), (0.025, 10, 3.246972780), (0.025, 2, 0.050635615968579),
    (0.5, 2, 1.3862943611198906), (0.99, 1, 6.6348966010212), (0.99, 4, 13.276704135987),
    (0.05, 4, 0.710723), (0.9, 2, 4.605170185988092)])
def test_chi2_ppf_known_values(p, df, want):
    assert chi2_ppf(p, df) == pytest.approx(want, rel=1e-6)


@pytest.mark.parametrize("df", [1, 2, 3, 4, 6, 9, 15, 30, 60])
@pytest.mark.parametrize("p", [0.01, 0.025, 0.1, 0.5, 0.9, 0.975, 0.99])
def test_chi2_ppf_inverts_cdf(p, df):
    assert chi2_cdf(chi2_ppf(p, df), df) == pytest.approx(p, abs=1e-9)


@pytest.mark.parametrize("df", [2, 4, 6, 8])
def test_chi2_even_df_has_closed_form(df):
    x = 7.3
    closed = 1 - math.exp(-x / 2) * sum((x / 2) ** k / math.factorial(k) for k in range(df // 2))
    assert chi2_cdf(x, df) == pytest.approx(closed, rel=1e-12)


@pytest.mark.parametrize("a,x", [(0.5, 0.2), (1, 1), (2, 3), (5, 2), (5, 9), (10, 10), (30, 25),
                                 (100, 90), (100, 120)])
def test_gamma_p_plus_q_is_one(a, x):
    assert gamma_p(a, x) + gamma_q(a, x) == pytest.approx(1.0, abs=1e-12)


@pytest.mark.parametrize("x", [0.1, 0.5, 1, 2, 5, 10])
def test_gamma_p_shape_one_is_exponential(x):
    assert gamma_p(1, x) == pytest.approx(1 - math.exp(-x), rel=1e-12)


def test_gamma_edge_cases():
    assert gamma_p(2, 0) == 0.0 and gamma_q(2, 0) == 1.0
    with pytest.raises(ValueError):
        gamma_p(0, 1)
    with pytest.raises(ValueError):
        gamma_p(1, -1)


@pytest.mark.parametrize("k", [0, 1, 2, 5, 10, 25])
@pytest.mark.parametrize("lam", [0.1, 0.8, 3, 9.5, 24])
def test_poisson_cdf_matches_direct_sum(k, lam):
    direct = sum(math.exp(-lam) * lam**i / math.factorial(i) for i in range(k + 1))
    assert poisson_cdf(k, lam) == pytest.approx(direct, rel=1e-10)


@pytest.mark.parametrize("k", [0, 1, 4, 12])
@pytest.mark.parametrize("lam", [0.3, 2, 7])
def test_poisson_pmf_matches_formula(k, lam):
    assert poisson_pmf(k, lam) == pytest.approx(math.exp(-lam) * lam**k / math.factorial(k),
                                                rel=1e-12)


def test_poisson_edges():
    assert poisson_cdf(-1, 3) == 0.0 and poisson_cdf(0, 0) == 1.0
    assert poisson_pmf(0, 0) == 1.0 and poisson_pmf(2, 0) == 0.0 and poisson_pmf(-1, 2) == 0.0
    with pytest.raises(ValueError):
        poisson_cdf(1, -1)


@pytest.mark.parametrize("x,lo,hi", [
    (0, 0.0, 3.688879454), (1, 0.025317, 5.571643), (2, 0.242209, 7.224687),
    (3, 0.618672, 8.767267), (4, 1.089865, 10.241589), (5, 1.623486, 11.668332),
    (10, 4.795389, 18.390356), (20, 12.2165, 30.8886)])
def test_exact_ci_known_values(x, lo, hi):
    got = poisson_exact_ci(x)
    assert got[0] == pytest.approx(lo, abs=1e-3) and got[1] == pytest.approx(hi, abs=1e-3)


def test_exact_ci_zero_count_upper_bound_is_minus_log_alpha_over_two():
    assert poisson_exact_ci(0)[1] == pytest.approx(-math.log(0.025), rel=1e-9)
    assert poisson_exact_ci(0, 0.9)[1] == pytest.approx(-math.log(0.05), rel=1e-9)


@pytest.mark.parametrize("x", range(0, 31))
def test_exact_ci_tail_probabilities_hit_alpha_over_two(x):
    lo, hi = poisson_exact_ci(x)
    assert 1 - poisson_cdf(x - 1, lo) == pytest.approx(0.025, abs=1e-9) if x else lo == 0
    assert poisson_cdf(x, hi) == pytest.approx(0.025, abs=1e-9)


@pytest.mark.parametrize("x", range(0, 31))
def test_midp_ci_tail_probabilities_hit_alpha_over_two(x):
    lo, hi = poisson_midp_ci(x)
    assert poisson_cdf(x - 1, hi) + 0.5 * poisson_pmf(x, hi) == pytest.approx(0.025, abs=1e-9)
    if x:
        assert 1 - poisson_cdf(x, lo) + 0.5 * poisson_pmf(x, lo) == pytest.approx(0.025,
                                                                                    abs=1e-9)
    else:
        assert lo == 0.0


@pytest.mark.parametrize("x", range(0, 31))
def test_midp_is_inside_exact(x):
    elo, ehi = poisson_exact_ci(x)
    mlo, mhi = poisson_midp_ci(x)
    assert elo <= mlo + 1e-12 and mhi <= ehi + 1e-12


def test_midp_zero_count_upper_is_log_twenty():
    assert poisson_midp_ci(0)[1] == pytest.approx(math.log(20), rel=1e-9)


@pytest.mark.parametrize("conf", [0.8, 0.9, 0.95, 0.99])
@pytest.mark.parametrize("x", [0, 1, 3, 8, 25])
def test_interval_contains_count_and_widens_with_confidence(x, conf):
    lo, hi = poisson_exact_ci(x, conf)
    assert lo <= x <= hi
    lo2, hi2 = poisson_exact_ci(x, min(conf + 0.005, 0.999))
    assert lo2 <= lo and hi2 >= hi


@pytest.mark.parametrize("x", [0, 1, 2, 5, 9])
def test_interval_bounds_increase_with_count(x):
    a, b = poisson_exact_ci(x), poisson_exact_ci(x + 1)
    assert b[0] > a[0] and b[1] > a[1]


def test_poisson_ci_dispatch():
    assert poisson_ci(4, 0.95, "exact") == poisson_exact_ci(4)
    assert poisson_ci(4, 0.95, "mid-p") == poisson_midp_ci(4)
    with pytest.raises(ValueError):
        poisson_ci(4, 0.95, "wald")


@pytest.mark.parametrize("bad", [0, 1, 1.5, -0.1])
def test_bad_confidence_rejected(bad):
    with pytest.raises(ValueError):
        poisson_exact_ci(3, bad)
    with pytest.raises(ValueError):
        poisson_midp_ci(3, bad)


def test_negative_count_rejected():
    with pytest.raises(ValueError):
        poisson_exact_ci(-1)
    with pytest.raises(ValueError):
        poisson_midp_ci(-1)


@pytest.mark.parametrize("shape,scale", [(0.5, 1), (1, 2), (3, 0.5), (10, 3)])
def test_gamma_ppf_bounds_and_inverse(shape, scale):
    assert gamma_ppf(0, shape, scale) == 0.0 and gamma_ppf(1, shape, scale) == math.inf
    q = gamma_ppf(0.3, shape, scale)
    assert gamma_p(shape, q / scale) == pytest.approx(0.3, abs=1e-9)


@pytest.mark.parametrize("args", [(-0.1, 1, 1), (1.1, 1, 1), (0.5, 0, 1), (0.5, 1, 0)])
def test_gamma_ppf_rejects_bad_arguments(args):
    with pytest.raises(ValueError):
        gamma_ppf(*args)


def test_chi2_ppf_rejects_bad_df():
    with pytest.raises(ValueError):
        chi2_ppf(0.5, 0)


def test_chi2_cdf_at_zero():
    assert chi2_cdf(0, 3) == 0.0 and chi2_cdf(-1, 3) == 0.0


@pytest.mark.parametrize("vals,m,med", [([1, 2, 3], 2, 2), ([1, 2, 3, 10], 4, 2.5),
                                        ([5], 5, 5), ([2, 2, 2, 2], 2, 2)])
def test_mean_and_median(vals, m, med):
    assert mean(vals) == m and median(vals) == med


def test_mean_and_median_of_nothing():
    assert mean([]) is None and median([]) is None
