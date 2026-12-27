"""Fit a real causal transfer function from the predicted control response."""
import json

import numpy as np
from scipy.signal import freqz

from model_pultec_hf_fir import ROOT, HFFirModel, controls, read_dataset


def fit(freq, target, rate, order=4):
    z = np.exp(-2j * np.pi * freq[:, None] / rate * np.arange(order + 1))
    matrix = np.column_stack((z, -target[:, None] * z[:, 1:]))
    weight = 1 / abs(target)
    for _ in range(5):
        mw = matrix * weight[:, None]
        tw = target * weight
        params = np.linalg.lstsq(np.vstack((mw.real, mw.imag)), np.r_[tw.real, tw.imag], rcond=1e-10)[0]
        num = params[:order+1]
        den = np.r_[1., params[order+1:]]
        weight = 1 / np.maximum(abs((z @ den) * target), 1e-6)
    poles = np.roots(den)
    outside = abs(poles) >= 0.999
    if np.any(outside):
        poles[outside] = 0.998 / poles[outside].conj()
        den = np.poly(poles).real
        scaled = z / ((z @ den) * target)[:, None]
        num = np.linalg.lstsq(np.vstack((scaled.real, scaled.imag)),
                              np.r_[np.ones(len(freq)), np.zeros(len(freq))], rcond=None)[0]
    return num, den


def main():
    model = HFFirModel(calibrated_cut=True)
    report = []
    for dataset in ("cut_holdout", "fractional"):
        rows, archive = read_dataset(ROOT / ("pultec_hf_" + dataset))
        with archive:
            for row in rows:
                if row["group"] == "neutral":
                    continue
                rate, *args = controls(row)
                f = model.grids[rate]
                target = np.exp(model.log_target(rate, *args))
                observed = archive[f"response_{row['index']:03d}"]
                band = (f >= 1000) & (f <= 18000)
                for channel in range(target.shape[1]):
                    num, den = fit(f, target[:, channel], rate)
                    _, h = freqz(num, den, worN=f[band], fs=rate)
                    _, full = freqz(num, den, worN=np.linspace(0,rate/2,8193), fs=rate)
                    err = h / observed[band,channel]
                    report.append(dict(dataset=dataset, controls=controls(row), channel=channel,
                                       radius=float(max(abs(np.roots(den)))),
                                       peak=float(max(abs(full))),
                                       db=float(max(abs(20*np.log10(abs(err))))),
                                       deg=float(max(abs(np.angle(err, deg=True))))))
    for name in ("cut_holdout","fractional"):
        sub = [r for r in report if r["dataset"] == name]
        print(name, {k:max(r[k] for r in sub) for k in ("db","deg","radius","peak")})
    (ROOT / "pultec_hf/rational-realization.json").write_text(
        json.dumps(report, indent=2, allow_nan=False)+"\n", encoding="utf-8")


if __name__ == "__main__":
    main()
