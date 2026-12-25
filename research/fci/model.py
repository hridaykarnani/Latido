"""One-factor model with missing data, estimated by EM: x_it = mu_i + lambda_i f_t + e_it, f_t ~ N(0, 1),
e_it ~ N(0, psi_i), independent. Each indicator is observed only in some months (an unbalanced panel: indicators start
at different dates and the latest month lacks the slow ones), and EM uses every observation there is.

The index in month t is the factor's generalized least squares estimate from the indicators observed that month
(Bartlett's score): f_t = sum_i w_it (x_it - mu_i), with w_it = (lambda_i / psi_i) / sum_{j observed} lambda_j^2 / psi_j.
So each indicator contributes w_it (x_it - mu_i), the contributions add up to the index exactly, and the index's
standard error, 1 / sqrt(sum_{j observed} lambda_j^2 / psi_j), is larger when fewer indicators are observed.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass
class Fit:
    columns: list[str]
    center: np.ndarray  # the standardization each column got before the fit (mean, sd)
    scale: np.ndarray
    mu: np.ndarray
    lam: np.ndarray
    psi: np.ndarray
    iterations: int
    loglik: float


def standardize(panel: pd.DataFrame) -> tuple[pd.DataFrame, np.ndarray, np.ndarray]:
    center = panel.mean().to_numpy()
    scale = panel.std().to_numpy()
    return (panel - center) / scale, center, scale


def _initial(z: np.ndarray, mask: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Loadings from the first eigenvector of the pairwise correlation matrix (missing pairs as zero)."""
    n = z.shape[1]
    corr = np.eye(n)
    for i in range(n):
        for j in range(i + 1, n):
            both = mask[:, i] & mask[:, j]
            if both.sum() > 12:
                c = np.corrcoef(z[both, i], z[both, j])[0, 1]
                corr[i, j] = corr[j, i] = c
    vals, vecs = np.linalg.eigh(corr)
    lam = vecs[:, -1] * np.sqrt(max(vals[-1], 1e-6))
    if lam.sum() < 0:
        lam = -lam
    psi = np.clip(1 - lam ** 2, 0.05, None)
    return lam, psi


def fit(panel: pd.DataFrame, max_iter: int = 3000, tol: float = 1e-8, psi_floor: float = 0.02,
        start: "Fit | None" = None, isotropic: bool = False) -> Fit:
    """EM for the one-factor model on an unbalanced panel (NaN where an indicator is not observed). `start` warm-starts
    from an earlier fit on the same columns (the real-time runs re-estimate month after month)."""
    zf, center, scale = standardize(panel)
    z = zf.to_numpy()
    mask = ~np.isnan(z)
    mk = mask.astype(float)
    zz = np.where(mask, z, 0.0)
    count = mk.sum(axis=0)
    if start is not None and start.columns == list(panel.columns):
        lam, psi, mu = start.lam.copy(), start.psi.copy(), start.mu.copy()
    else:
        lam, psi = _initial(z, mask)
        mu = np.zeros(z.shape[1])
    last = -np.inf
    it = 0
    for it in range(1, max_iter + 1):
        # E-step: posterior of f_t given the indicators observed in t
        prec = 1.0 + mk @ (lam ** 2 / psi)
        m = (mk * (zz - mu)) @ (lam / psi) / prec
        v = 1.0 / prec
        s2 = m ** 2 + v
        # M-step: each indicator regressed on [1, f] over the months it is observed (vectorized over indicators)
        a12 = mk.T @ m
        a22 = mk.T @ s2
        b1 = zz.sum(axis=0)
        b2 = zz.T @ m
        det = count * a22 - a12 ** 2
        mu = (a22 * b1 - a12 * b2) / det
        lam = (count * b2 - a12 * b1) / det
        resid = (mk * (zz ** 2 - 2 * zz * (mu + np.outer(m, lam)) + mu ** 2 + 2 * np.outer(m, mu * lam)
                       + np.outer(s2, lam ** 2))).sum(axis=0) / count
        psi = np.maximum(resid, psi_floor)
        if isotropic:  # probabilistic PCA: one noise variance for all indicators (no indicator can absorb the factor)
            psi = np.full_like(psi, max(float((resid * count).sum() / count.sum()), psi_floor))
        # log likelihood of the observed data, month by month (Sherman-Morrison and the determinant lemma)
        d = mk * (zz - mu)
        a = mk @ (lam ** 2 / psi)
        q = (d ** 2 / psi).sum(axis=1) - (d @ (lam / psi)) ** 2 / (1 + a)
        logdet = mk @ np.log(psi) + np.log(1 + a)
        ll = float((-0.5 * (q + logdet + mk.sum(axis=1) * np.log(2 * np.pi))).sum())
        if abs(ll - last) < tol * abs(ll):
            last = ll
            break
        last = ll
    if lam.sum() < 0:
        lam = -lam
    return Fit(list(panel.columns), center, scale, mu.copy(), lam.copy(), psi.copy(), it, last)


def scores(fit_: Fit, panel: pd.DataFrame) -> pd.DataFrame:
    """The index (Bartlett score), its standard error, the number of indicators and each indicator's contribution."""
    z = ((panel[fit_.columns] - fit_.center) / fit_.scale).to_numpy()
    mask = ~np.isnan(z)
    info = (mask * (fit_.lam ** 2 / fit_.psi)).sum(axis=1)
    weights = np.where(mask, (fit_.lam / fit_.psi), 0.0) / np.where(info > 0, info, np.nan)[:, None]
    contrib = weights * np.where(mask, z - fit_.mu, 0.0)
    out = pd.DataFrame(contrib, index=panel.index, columns=[f"c_{c}" for c in fit_.columns])
    out.insert(0, "n", mask.sum(axis=1))
    out.insert(0, "se", 1 / np.sqrt(info))
    out.insert(0, "fci", contrib.sum(axis=1))
    out.loc[mask.sum(axis=1) == 0, :] = np.nan
    return out


def loadings_table(fit_: Fit) -> pd.DataFrame:
    """Loadings, the share of each indicator's variance the factor explains, and its weight's signal-to-noise."""
    share = fit_.lam ** 2 / (fit_.lam ** 2 + fit_.psi)
    return pd.DataFrame({"loading": fit_.lam, "psi": fit_.psi, "r2": share, "lam_over_psi": fit_.lam / fit_.psi},
                        index=fit_.columns)
