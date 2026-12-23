"""Report raw T4 bins first, then compare common and group-specific slopes."""
import csv
import numpy as np
from benchmark_reviews import design, ar


def fit(x, w, n):
    beta = np.zeros(x.shape[1])
    for _ in range(20):
        p = 1/(1+np.exp(-x@beta))
        h = x.T @ ((n*p*(1-p))[:, None]*x)
        step = np.linalg.lstsq(h, x.T@(w-n*p), rcond=1e-10)[0]
        beta += step
        if abs(step).max() < 1e-9:
            break
    # Sandwich covariance, clustered by draft (one row per draft).
    influence = ((w-n*p)[:, None]*x) @ np.linalg.pinv(h)
    return beta, influence.T @ influence


def cv(x, w, n):
    folds = np.random.default_rng(42).permutation(len(n)) % 5
    logits = np.empty(len(n))
    for i in range(5):
        test = folds == i
        logits[test] = x[test] @ fit(x[~test], w[~test], n[~test])[0]
    return 1000*np.sum(n*np.logaddexp(0, logits)-w*logits)/n.sum()


def report(rows, t, plan, cap, path):
    x = design(rows, -6)
    w, n = rows[:, -2:].T
    pairs = np.array(ar.PAIRS)[x[:, :10].argmax(1)]
    groups = [('all', np.repeat('all', len(t))), ('pair', pairs), ('plan', plan)]
    bounds = [0, 6.8, 7.2, 7.6, 8, 8.2, 10]
    with path.open('w', encoding='utf8', newline='') as f:
        out = csv.writer(f, lineterminator='\n')
        out.writerow(['group', 'name', 'min_t4', 'exclude_t4', 'decks', 'wins', 'games', 'win_pct'])
        for kind, group in groups:
            for label in np.unique(group):
                for lo, hi in zip(bounds, bounds[1:]):
                    j = (group == label) & (t >= lo) & (t < hi)
                    rate = round(100*w[j].sum()/n[j].sum(), 3) if j.any() else ''
                    out.writerow([kind, label, lo, hi, j.sum(), int(w[j].sum()), int(n[j].sum()), rate])
    delta = np.minimum(t-cap, 0)
    for kind, group in groups:
        labels = np.unique(group)
        flags = (group[:, None] == labels).astype(float)
        base = np.column_stack((x, flags[:, 1:])) if kind == 'plan' else x
        extended = np.column_stack((base, delta[:, None]*flags))
        print(kind, 'pooled and separate CV losses', cv(np.column_stack((base, delta)), w, n),
              cv(extended, w, n))
        k = len(labels)
        b, cov = fit(extended, w, n)
        b, cov = b[-k:], cov[-k:, -k:]
        if k > 1:
            contrast = np.eye(k)[1:] - np.eye(k)[0]
            diff = contrast @ b
            print('Wald', diff @ np.linalg.pinv(contrast @ cov @ contrast.T) @ diff, 'df', k-1)
        for label, slope, se in zip(labels, b, np.sqrt(np.diag(cov))):
            j = group == label
            print(label, j.sum(), round(np.mean(t[j]), 3), round(100*w[j].sum()/n[j].sum(), 2),
                  'slope', round(slope, 4), 'SE', round(se, 4))
