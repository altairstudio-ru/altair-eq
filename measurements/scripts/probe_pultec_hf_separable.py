"""Evaluate independent HF boost/cut interpolation on withheld combinations."""

import json
from pathlib import Path

import numpy as np
from scipy.interpolate import PchipInterpolator


def interpolate(nodes, curves, value, method):
    curves = np.stack(curves)
    if method == "pchip":
        return PchipInterpolator(nodes, curves.real)(value) + 1j * PchipInterpolator(
            nodes, curves.imag)(value)
    right = np.searchsorted(nodes, value)
    left = right - 1
    weight = (value - nodes[left]) / (nodes[right] - nodes[left])
    return (1 - weight) * curves[left] + weight * curves[right]


def main():
    root = Path(__file__).resolve().parents[1] / "results" / "pultec_hf"
    rows = json.loads((root / "summary.json").read_text(encoding="utf-8"))["rows"]
    with np.load(root / "responses.npz") as archive:
        axes = {}
        for row in rows:
            group = row["group"]
            if group not in ("boost", "cut"):
                continue
            response = archive[f"response_{row['index']:03d}"]
            key = ((row["rate"], group, row["boost_khz"], row["bandwidth"])
                   if group == "boost" else (row["rate"], group, row["cut_khz"]))
            axes.setdefault(key, {})[row[group]] = (
                np.log(np.abs(response)) + 1j * np.unwrap(np.angle(response), axis=0)
            )

        def amount(key, value, method):
            axis = axes[key]
            nodes = sorted(axis)
            return interpolate([0] + nodes, [np.zeros_like(axis[nodes[0]])]
                               + [axis[node] for node in nodes], value, method)

        results = []
        for row in rows:
            if row["group"] != "joint_holdout":
                continue
            rate = row["rate"]
            measured = archive[f"response_{row['index']:03d}"]
            band = (archive[f"frequency_{rate}"] >= 1000) & (archive[f"frequency_{rate}"] <= 18000)
            for method in ("linear", "pchip"):
                bandwidths = (0, 5, 10)
                boost = interpolate(bandwidths,
                                    [amount((rate, "boost", row["boost_khz"], q),
                                            row["boost"], method) for q in bandwidths],
                                    row["bandwidth"], method)
                cut = amount((rate, "cut", row["cut_khz"]), row["cut"], method)
                error = np.exp(boost[band] + cut[band]) / measured[band]
                results.append(dict(row, method=method,
                                    max_db=float(np.max(np.abs(20 * np.log10(np.abs(error))))),
                                    max_deg=float(np.max(np.abs(np.angle(error, deg=True))))))

    (root / "separable-probe.json").write_text(
        json.dumps({"band_hz": [1000, 18000], "rows": results}, indent=2) + "\n",
        encoding="utf-8")
    for method in ("linear", "pchip"):
        for rate in (44100, 48000, 96000):
            subset = [r for r in results if r["method"] == method and r["rate"] == rate]
            print(method, rate, len(subset), "max dB", round(max(r["max_db"] for r in subset), 4),
                  "max deg", round(max(r["max_deg"] for r in subset), 4),
                  "within diagnostic limits", sum(r["max_db"] <= 0.1 and r["max_deg"] <= 2 for r in subset))


if __name__ == "__main__":
    main()
