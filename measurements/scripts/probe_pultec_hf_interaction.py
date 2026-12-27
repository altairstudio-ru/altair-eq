"""Test interpolation of the joint HF residual along attenuation at B7/Q3."""

import json
from pathlib import Path

import numpy as np

from probe_pultec_hf_exact_axes import read_dataset
from probe_pultec_hf_separable import interpolate
from render_pultec_hf_grid import acquisition_rows


def key(row):
    return tuple(row[field] for field in
                 ("rate", "group", "boost_khz", "boost", "bandwidth", "cut_khz", "cut"))


def load(path, exact=False, training=False):
    rows, archive = read_dataset(path)
    with archive:
        expected = list(acquisition_rows(exact, training))
        if [key(r) for r in rows] != [key(r) for r in expected]:
            raise ValueError(f"Incomplete or reordered dataset: {path}")
        curves = {}
        grids = {}
        neutrals = {}
        for row in rows:
            rate = row["rate"]
            if row["group"] == "neutral":
                grids[rate] = archive[f"frequency_{rate}"]
                neutrals[rate] = row["sha256"]
            response = archive[f"response_{row['index']:03d}"]
            curves[key(row)] = np.log(np.abs(response)) + 1j * np.unwrap(np.angle(response), axis=0)
    return rows, curves, grids, neutrals


def main():
    root = Path(__file__).resolve().parents[1] / "results"
    rows, base, grids, neutral = load(root / "pultec_hf")
    _, axes, exact_grids, exact_neutral = load(root / "pultec_hf_exact_axes", exact=True)
    _, train, train_grids, train_neutral = load(root / "pultec_hf_interaction", training=True)
    if neutral != exact_neutral or neutral != train_neutral:
        raise ValueError("Repeated neutral WAV hashes differ")
    for rate in grids:
        np.testing.assert_array_equal(grids[rate], exact_grids[rate])
        np.testing.assert_array_equal(grids[rate], train_grids[rate])

    results = []
    for row in rows:
        if row["group"] != "joint_holdout":
            continue
        rate, _, bf, boost, q, cf, cut = key(row)
        boost_axis = axes[rate, "boost", bf, boost, q, 10, 0]
        cut_axis = axes[rate, "cut", 8, 0, 5, cf, cut]
        residuals = [train[rate, "joint_train", bf, boost, q, cf, amount] - boost_axis
                     - base[rate, "cut", 8, 0, 5, cf, amount] for amount in (2, 5)]
        correction = interpolate([2, 5], residuals, cut, "linear")
        levels = (2, 5, 10)
        zero = np.zeros_like(boost_axis)
        def pchip_amount(curves, value):
            return interpolate([0, *levels], [zero, *curves], value, "pchip")

        widths = (0, 5, 10)
        boost_estimate = interpolate(widths, [
            pchip_amount([base[rate, "boost", bf, level, width, 10, 0]
                          for level in levels], boost) for width in widths], q, "pchip")
        cut_estimate = pchip_amount([base[rate, "cut", 8, 0, 5, cf, level]
                                     for level in levels], cut)
        band = (grids[rate] >= 1000) & (grids[rate] <= 18000)
        for method, prediction in (("exact_axes", boost_axis + cut_axis),
                                   ("measured_boost_pchip_cut", boost_axis + cut_estimate),
                                   ("pchip_axes", boost_estimate + cut_estimate)):
            delta = (prediction + correction - base[key(row)])[band]
            db = float(np.max(np.abs(delta.real)) * 20 / np.log(10))
            deg = float(np.max(np.abs(np.angle(np.exp(1j * delta.imag), deg=True))))
            results.append(dict(rate=rate, boost_khz=bf, cut_khz=cf, method=method,
                                max_db=db, max_deg=deg, passed=db <= 0.1 and deg <= 2))
    report = {"band_hz": [1000, 18000], "diagnostic_limits": {"db": 0.1, "deg": 2},
              "rows": results}
    (root / "pultec_hf_interaction/holdout.json").write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    for method in ("exact_axes", "measured_boost_pchip_cut", "pchip_axes"):
        subset = [r for r in results if r["method"] == method]
        print(method, sum(r["passed"] for r in subset), "/", len(subset),
              "max dB", max(r["max_db"] for r in subset), "max deg", max(r["max_deg"] for r in subset))


if __name__ == "__main__":
    main()
