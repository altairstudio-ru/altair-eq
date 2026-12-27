"""Check a two-port interaction hypothesis on independent joint settings."""

import json
from pathlib import Path

import numpy as np

from probe_pultec_hf_exact_axes import read_dataset
from probe_pultec_hf_interaction import load


def coupling_features(boost, cut, reciprocal_cut=False):
    # Changes in the two transfer functions vanish on their neutral axes.
    return (1 - np.exp(-boost)) * (1 - np.exp(-cut if reciprocal_cut else cut))


def main():
    root = Path(__file__).resolve().parents[1] / "results"
    _, base, grids, neutral = load(root / "pultec_hf")
    _, exact, _, exact_hash = load(root / "pultec_hf_exact_axes", exact=True)
    _, training, _, train_hash = load(root / "pultec_hf_interaction", training=True)
    rows, archive = read_dataset(root / "pultec_hf_validation")
    validation_hash = {r["rate"]: r["sha256"] for r in rows if r["group"] == "neutral"}
    if not neutral == exact_hash == train_hash == validation_hash:
        raise ValueError("Neutral renders differ")
    results = []
    with archive:
        def response(row):
            return archive[f"response_{row['index']:03d}"]

        for row in rows:
            if row["group"] != "joint_validation":
                continue
            rate, bf, cf = row["rate"], row["boost_khz"], row["cut_khz"]
            np.testing.assert_array_equal(archive[f"frequency_{rate}"], grids[rate])
            band = (grids[rate] >= 1000) & (grids[rate] <= 18000)
            boost = exact[rate, "boost", bf, 7, 3, 10, 0][band]
            features, reciprocal_features, targets = [], [], []
            for amount in (2, 5):
                cut = base[rate, "cut", 8, 0, 5, cf, amount][band]
                joint = training[rate, "joint_train", bf, 7, 3, cf, amount][band]
                features.append(coupling_features(boost, cut))
                reciprocal_features.append(coupling_features(boost, cut, True))
                targets.append(1 - np.exp(boost + cut - joint))
            coef = (np.sum(np.conj(features) * targets, axis=0)
                    / (np.sum(np.abs(features)**2, axis=0) + 1e-14))
            reciprocal_coef = (np.sum(np.conj(reciprocal_features) * targets, axis=0)
                               / (np.sum(np.abs(reciprocal_features)**2, axis=0) + 1e-14))
            boost_row, cut_row = rows[row["index"] - 2:row["index"]]
            if (boost_row["group"], cut_row["group"]) != ("boost", "cut"):
                raise ValueError("Expected paired reference axes")
            measured_boost, measured_cut = response(boost_row)[band], response(cut_row)[band]
            baseline = measured_boost * measured_cut
            features_test = (1 - 1 / measured_boost) * (1 - measured_cut)
            reciprocal_test = (1 - 1 / measured_boost) * (1 - 1 / measured_cut)
            for method, predicted in (("independent", baseline),
                                      ("reciprocal_cut", baseline / (1 - reciprocal_coef * reciprocal_test)),
                                      ("coupled", baseline / (1 - coef * features_test))):
                ratio = predicted / response(row)[band]
                results.append(dict(row, method=method,
                                    db=float(np.max(np.abs(20 * np.log10(np.abs(ratio))))),
                                    deg=float(np.max(np.abs(np.angle(ratio, deg=True))))))
    if len(results) != 27:
        raise ValueError("Incomplete validation")
    (root / "pultec_hf_validation/coupling.json").write_text(
        json.dumps(results, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    for row in results:
        print(row["rate"], row["boost"], row["method"], round(row["db"], 4), round(row["deg"], 3))


if __name__ == "__main__":
    main()
