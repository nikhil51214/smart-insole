"""Exploratory Bayesian optimisation of BaTiO3 loading with Gaussian-process regression.

With very few independent samples this is a tool for choosing the next experiment, not for locating a
validated optimum. Literature points can be added only with a citation, and are combined on a
normalised (0-1, relative to each source's maximum) scale because absolute voltages from different
set-ups are not comparable.
"""
from __future__ import annotations

import numpy as np
from scipy.stats import norm
from sklearn.gaussian_process import GaussianProcessRegressor
from sklearn.gaussian_process.kernels import ConstantKernel, Matern, WhiteKernel


def run_optimization(observations: list[dict], references: list[dict] | None = None, x_min: float = 0.0,
                     x_max: float = 40.0, xi: float = 0.01, normalize: bool | None = None, min_gap: float = 1.0) -> dict:
    """observations: [{composition_wt_pct, value, n_recordings, experiment_ids}]"""
    references = references or []
    if not observations:
        raise ValueError("No experimental observations available for the selected metric.")
    if len({o["composition_wt_pct"] for o in observations}) < 2:
        raise ValueError("At least two measured compositions are needed to fit a response surface; with one, any "
                         "suggested next composition would come from the model's assumptions alone.")
    use_norm = bool(references) if normalize is None else normalize
    X, y, src = [], [], []
    obs_max = max(o["value"] for o in observations)
    if use_norm and obs_max <= 0:
        raise ValueError("This metric is not positive for any recording, so it cannot be normalised against "
                         "published reference points. Turn off reference points or choose another target.")
    obs_max = obs_max or 1.0
    for o in observations:
        X.append(o["composition_wt_pct"]); y.append(o["value"] / obs_max if use_norm else o["value"]); src.append("experiment")
    for r in references:
        X.append(r["composition_wt_pct"]); y.append(r["normalized_response"]); src.append("reference")
    X = np.asarray(X, float).reshape(-1, 1)
    y = np.asarray(y, float)
    LS_B, NOISE_B = (3.0, 60.0), (1e-4, 1.0)

    def make_gp():
        kernel = ConstantKernel(1.0, (1e-2, 1e2)) * Matern(length_scale=10.0, length_scale_bounds=LS_B, nu=2.5) \
            + WhiteKernel(noise_level=0.05, noise_level_bounds=NOISE_B)
        return GaussianProcessRegressor(kernel=kernel, normalize_y=True, n_restarts_optimizer=8, random_state=0)

    gp = make_gp()
    gp.fit(X, y)
    amp = float(gp.kernel_.k1.k1.constant_value)
    ls = float(gp.kernel_.k1.k2.length_scale)
    nl = float(gp.kernel_.k2.noise_level)
    at_bounds = [name for name, val, (lo, hi) in (("signal_variance", amp, (1e-2, 1e2)), ("length_scale", ls, LS_B), ("noise_level", nl, NOISE_B))
                 if val <= lo * 1.01 or val >= hi * 0.99]
    # leave-one-out check of predictive skill on the experimental points (references always kept in training)
    loo = None
    exp_idx = [i for i, s_ in enumerate(src) if s_ == "experiment"]
    if len(exp_idx) >= 3:
        err_gp, err_mean, covered = [], [], 0
        for i in exp_idx:
            keep = np.array([j != i for j in range(len(y))])
            g = make_gp().fit(X[keep], y[keep])
            m_, s_ = g.predict(X[i:i + 1], return_std=True)
            err_gp.append(float(m_[0] - y[i]))
            err_mean.append(float(np.mean(y[keep]) - y[i]))
            covered += int(abs(m_[0] - y[i]) <= 1.96 * s_[0])
        rmse_gp = float(np.sqrt(np.mean(np.square(err_gp))))
        rmse_mean = float(np.sqrt(np.mean(np.square(err_mean))))
        loo = {"rmse_gp": rmse_gp, "rmse_mean_of_others": rmse_mean,
               "skill_vs_mean": (1 - rmse_gp / rmse_mean) if rmse_mean > 0 else None,
               "coverage_95": covered / len(exp_idx), "n": len(exp_idx)}
    grid = np.linspace(x_min, x_max, int((x_max - x_min) / 0.25) + 1)
    mu, sd = gp.predict(grid.reshape(-1, 1), return_std=True)
    best = float(np.max(y))
    with np.errstate(divide="ignore", invalid="ignore"):
        z = (mu - best - xi) / sd
        ei = np.where(sd > 0, (mu - best - xi) * norm.cdf(z) + sd * norm.pdf(z), 0.0)
    noise_var = float(gp.kernel_.k2.noise_level) * (np.std(y) ** 2 if np.std(y) > 0 else 1.0)
    info_gain = 0.5 * np.log1p(sd ** 2 / max(noise_var, 1e-12))
    tested = X.ravel()
    mask = np.array([np.min(np.abs(tested - g)) >= min_gap for g in grid])
    ei_m = np.where(mask, ei, -np.inf)
    ig_m = np.where(mask, info_gain, -np.inf)
    sugg = float(grid[int(np.argmax(ei_m))])
    sugg_ig = float(grid[int(np.argmax(ig_m))])
    n_exp = sum(1 for s_ in src if s_ == "experiment")
    skill_note = ""
    if loo and (loo["skill_vs_mean"] is None or loo["skill_vs_mean"] <= 0.1):
        skill_note = (f" Leave-one-out check: the model predicts a held-out composition no better than the mean of the others "
                      f"(RMSE {loo['rmse_gp']:.3g} versus {loo['rmse_mean_of_others']:.3g}), so it has no demonstrated predictive skill "
                      "and the suggestion reflects the model's assumptions rather than the data.")
    if at_bounds:
        skill_note += (" Fitted hyperparameters sit at their bounds (" + ", ".join(at_bounds) + "), so they are not identified by "
                       "the data.")
    return {
        "grid": grid.tolist(), "mean": mu.tolist(), "std": sd.tolist(), "lower95": (mu - 1.96 * sd).tolist(),
        "upper95": (mu + 1.96 * sd).tolist(), "expected_improvement": ei.tolist(), "information_gain": info_gain.tolist(),
        "observations": [{"x": float(a), "y": float(b), "source": s} for a, b, s in zip(X.ravel(), y, src)],
        "suggested_next_composition_wt_pct": sugg, "suggestion_rule": "maximum expected improvement (EI), excluding loadings within "
                                                                     f"{min_gap:g} wt% of already-tested points",
        "max_information_gain_composition_wt_pct": sugg_ig,
        "predicted_best_composition_wt_pct": float(grid[int(np.argmax(mu))]),
        "kernel": str(gp.kernel_), "normalized_scale": use_norm,
        "hyperparameters_at_bounds": at_bounds, "leave_one_out": loo,
        "n_experimental_points": n_exp, "n_reference_points": len(references),
        "limitation": (f"Only {n_exp} independent experimental point(s). The Gaussian process interpolates between very few "
                       "samples and its uncertainty band reflects model assumptions as much as data. Use the suggestion to "
                       "choose the next composition to fabricate, not as a validated optimum." + skill_note),
    }
