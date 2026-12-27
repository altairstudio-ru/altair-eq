"""Compare loading corrections learned only on joint B7/Q3 training slices."""

import json
from pathlib import Path

import numpy as np

from model_pultec_hf_fir import HFFirModel, interpolate
from probe_hf_boost_resonator import predict_physical_boost
from probe_pultec_hf_exact_axes import read_dataset
from probe_pultec_hf_interaction import key, load

ROOT = Path(__file__).resolve().parents[1] / "results"


def divide(numerator, denominator):
    return numerator * denominator.conj() / (abs(denominator) ** 2 + 1e-16)


def metric(predicted, observed):
    ratio = predicted / observed
    return dict(db=float(np.max(abs(20 * np.log10(abs(ratio))))),
                deg=float(np.max(abs(np.angle(ratio, deg=True)))))


def forecast(boost, cut, boost_amount, a, anchor_boost, anchor_cuts, anchor_joints,
             reference_sensitivity):
    delta = boost - 1
    delta_0 = anchor_boost - 1
    joint_on_cut = anchor_joints / anchor_cuts
    residuals = joint_on_cut - anchor_boost
    boost_ratio = divide(delta, delta_0)
    load_0 = divide(-residuals, joint_on_cut - 1)
    mix = (a - 2) / 3

    def cut_lerp(values):
        return values[0] * (a / 2) if a < 2 else values[0] + mix * (values[1] - values[0])

    def feature_fit(feature, observed, current):
        coefficient = np.sum(feature.conj() * observed, axis=0) / (
            np.sum(abs(feature) ** 2, axis=0) + 1e-16)
        return coefficient * current

    results = {"independent": boost * cut}
    nominal_log = cut_lerp(np.log(joint_on_cut / anchor_boost))
    results["linear_log"] = boost * cut * np.exp(boost_amount / 7 * nominal_log)
    results["additive_delta"] = cut * (boost + boost_ratio * cut_lerp(residuals))
    results["additive_sensitivity"] = cut * (boost + boost_ratio * reference_sensitivity
                                              * cut_lerp(residuals))
    cut_transfer = 1 - anchor_cuts
    cut_reciprocal = 1 - 1 / anchor_cuts
    for label, load in (
        ("lerp", cut_lerp(load_0)),
        ("cut", feature_fit(cut_transfer, load_0, 1 - cut)),
        ("reciprocal_cut", feature_fit(cut_reciprocal, load_0, 1 - 1 / cut)),
    ):
        for name, scale in (
            ("constant", 1),
            ("amount", boost_amount / 7),
            ("delta", boost_ratio),
            ("sensitivity", reference_sensitivity),
            ("sensitivity_sq", reference_sensitivity ** 2),
        ):
            results[f"load_{label}_{name}"] = cut * (1 + delta / (1 + scale * load))
    return results


def main():
    model = HFFirModel(calibrated_cut=True, physical_boost=True)
    _, exact, grids, neutral = load(ROOT / "pultec_hf_exact_axes", exact=True)
    _, training, train_grids, train_neutral = load(ROOT / "pultec_hf_interaction", training=True)
    if neutral != train_neutral:
        raise ValueError("Neutral renders differ")
    results = []
    for dataset in ("pultec_hf", "pultec_hf_validation", "pultec_hf_fractional"):
        rows, archive = read_dataset(ROOT / dataset)
        with archive:
            hashes = {r["rate"]: r["sha256"] for r in rows if r["group"] == "neutral"}
            if hashes != neutral:
                raise ValueError(f"Different neutral: {dataset}")
            for row in rows:
                if not row["group"].startswith("joint"):
                    continue
                rate, _, bf, b, q, cf, a = key(row)
                freq = grids[rate]
                np.testing.assert_array_equal(freq, archive[f"frequency_{rate}"])
                np.testing.assert_array_equal(freq, train_grids[rate])
                band = (freq >= 1000) & (freq <= 18000)
                anchor_boost = np.exp(exact[rate, "boost", bf, 7, 3, 10, 0][band])
                anchor_cuts = np.exp([model.base[rate, "cut", 8, 0, 5, cf, at][band]
                                      for at in (2, 5)])
                anchor_joints = np.exp([training[rate, "joint_train", bf, 7, 3, cf, at][band]
                                        for at in (2, 5)])
                axes = {}
                if dataset == "pultec_hf":
                    axes["exact"] = anchor_boost, np.exp(exact[rate, "cut", 8, 0, 5, cf, 4][band])
                elif dataset == "pultec_hf_validation":
                    boost_row, cut_row = rows[row["index"] - 2:row["index"]]
                    if (boost_row["group"], cut_row["group"]) != ("boost", "cut"):
                        raise ValueError("Expected paired isolated axes")
                    axes["exact"] = tuple(archive[f"response_{r['index']:03d}"][band]
                                          for r in (boost_row, cut_row))
                predicted_boost = predict_physical_boost(model.resonators, rate, bf, b, q, freq[band])[:, None]
                predicted_anchor = predict_physical_boost(model.resonators, rate, bf, 7, 3, freq[band])[:, None]
                reference_sensitivity = divide(predicted_boost - 1, predicted_anchor - 1) * (7 / b) ** 2
                cut_curve = np.stack([np.zeros_like(anchor_boost), *[
                    model.base[rate, "cut", 8, 0, 5, cf, level][band]
                    for level in model.cut_amounts[1:]]])
                axes["estimated"] = predicted_boost, np.exp(interpolate(model.cut_amounts, cut_curve, a))
                observed = archive[f"response_{row['index']:03d}"][band]
                for axis_source, (boost, cut) in axes.items():
                    for method, response in forecast(boost, cut, b, a, anchor_boost, anchor_cuts,
                                                     anchor_joints, reference_sensitivity).items():
                        results.append(dict(row, dataset=dataset, axes=axis_source,
                                            method=method, **metric(response, observed)))
    (ROOT / "pultec_hf" / "loaded-resonator-probe.json").write_text(
        json.dumps(dict(band_hz=[1000, 18000], rows=results), indent=2, allow_nan=False) + "\n",
        encoding="utf-8")
    for dataset, axes in sorted({(r["dataset"], r["axes"]) for r in results}):
        methods = {}
        for row in results:
            if (row["dataset"], row["axes"]) == (dataset, axes):
                methods.setdefault(row["method"], []).append(row)
        scores = [(max(r["db"] for r in rows), max(r["deg"] for r in rows), method)
                  for method, rows in methods.items()]
        print(dataset, axes, len(next(iter(methods.values()))), sorted(scores)[:4])


if __name__ == "__main__":
    main()
