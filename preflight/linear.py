"""Small numpy versions of the three pieces the estimator needs: L2 logistic regression, ridge regression
and grouped K-fold. (scikit-learn's compiled modules are blocked by an application-control policy on the
dev machine, and these are a few lines each.) The intercept is never penalized, as in scikit-learn.
"""
from __future__ import annotations

import numpy as np


def logistic_fit(X: np.ndarray, y: np.ndarray, C: float = 1.0, iters: int = 100, tol: float = 1e-8):
    """L2-penalized logistic regression by Newton's method. Loss = sum log-loss + ||w||^2 / (2C).
    Returns (coef, intercept)."""
    n, k = X.shape
    A = np.hstack([X, np.ones((n, 1))])
    w = np.zeros(k + 1)
    reg = np.full(k + 1, 1.0 / C)
    reg[-1] = 0.0
    for _ in range(iters):
        z = np.clip(A @ w, -30, 30)
        p = 1 / (1 + np.exp(-z))
        g = A.T @ (p - y) + reg * w
        H = (A * (p * (1 - p))[:, None]).T @ A + np.diag(reg) + 1e-9 * np.eye(k + 1)
        step = np.linalg.solve(H, g)
        w -= step
        if np.max(np.abs(step)) < tol:
            break
    return w[:-1], float(w[-1])


def ridge_fit(X: np.ndarray, y: np.ndarray, alpha: float = 1.0):
    """Ridge regression with an unpenalized intercept (center, solve, un-center)."""
    xm, ym = X.mean(axis=0), y.mean()
    Xc = X - xm
    coef = np.linalg.solve(Xc.T @ Xc + alpha * np.eye(X.shape[1]), Xc.T @ (y - ym))
    return coef, float(ym - xm @ coef)


def group_kfold(groups, k: int):
    """Deterministic grouped folds: groups sorted by size (largest first), each to the currently
    smallest fold (scikit-learn's GroupKFold rule). Yields (train_idx, test_idx)."""
    groups = np.asarray(groups)
    uniq, inv, counts = np.unique(groups, return_inverse=True, return_counts=True)
    k = min(k, len(uniq))
    fold_of = np.zeros(len(uniq), int)
    load = np.zeros(k)
    for g in np.argsort(-counts, kind="stable"):
        f = int(np.argmin(load))
        fold_of[g] = f
        load[f] += counts[g]
    row_fold = fold_of[inv]
    for f in range(k):
        yield np.where(row_fold != f)[0], np.where(row_fold == f)[0]
