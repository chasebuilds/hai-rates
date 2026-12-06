"""Poisson and gamma numerics (stdlib only): chi-square quantiles and exact or mid-p intervals."""

from __future__ import annotations

import math

_EPS = 1e-15
_TINY = 1e-300


def gamma_p(a: float, x: float) -> float:
    """Regularized lower incomplete gamma P(a, x) (series below a + 1, fraction above)."""
    if a <= 0:
        raise ValueError("a must be positive")
    if x < 0:
        raise ValueError("x must not be negative")
    if x == 0:
        return 0.0
    if x < a + 1:
        term = total = 1.0 / a
        n = a
        for _ in range(2000):
            n += 1
            term *= x / n
            total += term
            if abs(term) < abs(total) * _EPS:
                break
        return min(1.0, total * math.exp(-x + a * math.log(x) - math.lgamma(a)))
    return 1.0 - _gamma_q_fraction(a, x)


def gamma_q(a: float, x: float) -> float:
    """Regularized upper incomplete gamma Q(a, x) = 1 - P(a, x)."""
    if x == 0:
        return 1.0
    if x < a + 1:
        return 1.0 - gamma_p(a, x)
    return _gamma_q_fraction(a, x)


def _gamma_q_fraction(a: float, x: float) -> float:
    b = x + 1.0 - a
    c = 1.0 / _TINY
    d = 1.0 / b
    h = d
    for i in range(1, 2000):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < _TINY:
            d = _TINY
        c = b + an / c
        if abs(c) < _TINY:
            c = _TINY
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < _EPS:
            break
    return min(1.0, h * math.exp(-x + a * math.log(x) - math.lgamma(a)))


def poisson_cdf(k: int, lam: float) -> float:
    """P(X <= k) for X ~ Poisson(lam)."""
    if k < 0:
        return 0.0
    if lam < 0:
        raise ValueError("lam must not be negative")
    if lam == 0:
        return 1.0
    return gamma_q(k + 1, lam)


def poisson_pmf(k: int, lam: float) -> float:
    if k < 0:
        return 0.0
    if lam == 0:
        return 1.0 if k == 0 else 0.0
    return math.exp(-lam + k * math.log(lam) - math.lgamma(k + 1))


def chi2_cdf(x: float, df: float) -> float:
    return gamma_p(df / 2.0, x / 2.0) if x > 0 else 0.0


def _bisect(f, lo: float, hi: float) -> float:
    """Root of an increasing f on [lo, hi] with f(lo) <= 0 <= f(hi)."""
    for _ in range(300):
        mid = (lo + hi) / 2.0
        if f(mid) < 0:
            lo = mid
        else:
            hi = mid
        if hi - lo <= 1e-14 * max(1.0, hi):
            break
    return (lo + hi) / 2.0


def gamma_ppf(p: float, shape: float, scale: float = 1.0) -> float:
    """Quantile of a gamma distribution (shape, scale)."""
    if not 0 <= p <= 1:
        raise ValueError("p must be between 0 and 1")
    if shape <= 0 or scale <= 0:
        raise ValueError("shape and scale must be positive")
    if p == 0:
        return 0.0
    if p == 1:
        return math.inf
    hi = max(1.0, shape)
    while gamma_p(shape, hi) < p:
        hi *= 2.0
    return scale * _bisect(lambda x: gamma_p(shape, x) - p, 0.0, hi)


def chi2_ppf(p: float, df: float) -> float:
    """Quantile of a chi-square distribution with df degrees of freedom."""
    if df <= 0:
        raise ValueError("df must be positive")
    return gamma_ppf(p, df / 2.0, 2.0)


def _alpha(confidence: float) -> float:
    if not 0 < confidence < 1:
        raise ValueError("confidence must be between 0 and 1 (exclusive)")
    return 1.0 - confidence


def poisson_exact_ci(x: int, confidence: float = 0.95) -> tuple[float, float]:
    """Exact (Garwood) interval for a Poisson mean given a count x, from chi-square quantiles."""
    if x < 0:
        raise ValueError("count must not be negative")
    a = _alpha(confidence)
    lo = 0.0 if x == 0 else chi2_ppf(a / 2.0, 2 * x) / 2.0
    hi = chi2_ppf(1.0 - a / 2.0, 2 * x + 2) / 2.0
    return lo, hi


def poisson_midp_ci(x: int, confidence: float = 0.95) -> tuple[float, float]:
    """Mid-p interval for a Poisson mean: tail probability plus half the point probability."""
    if x < 0:
        raise ValueError("count must not be negative")
    a = _alpha(confidence)

    def upper_gap(lam: float) -> float:
        # decreasing in lam: P(X < x) + 0.5 P(X = x) - a/2
        return poisson_cdf(x - 1, lam) + 0.5 * poisson_pmf(x, lam) - a / 2.0

    def lower_gap(lam: float) -> float:
        # increasing in lam: a/2 - (P(X > x) + 0.5 P(X = x))
        return a / 2.0 - (1.0 - poisson_cdf(x, lam) + 0.5 * poisson_pmf(x, lam))

    hi = max(1.0, float(x))
    while upper_gap(hi) > 0:
        hi *= 2.0
    upper = _bisect(lambda lam: -upper_gap(lam), 0.0, hi)
    if x == 0:
        return 0.0, upper
    lower = _bisect(lambda lam: -lower_gap(lam), 0.0, float(x))
    return lower, upper


def poisson_ci(x: int, confidence: float = 0.95, method: str = "exact") -> tuple[float, float]:
    if method == "exact":
        return poisson_exact_ci(x, confidence)
    if method == "mid-p":
        return poisson_midp_ci(x, confidence)
    raise ValueError(f"method must be 'exact' or 'mid-p', got {method!r}")


def mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def median(values: list[float]) -> float | None:
    if not values:
        return None
    xs = sorted(values)
    n = len(xs)
    return float(xs[n // 2]) if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2.0
