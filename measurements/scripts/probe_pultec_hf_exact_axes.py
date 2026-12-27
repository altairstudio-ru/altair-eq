"""Measure the residual after multiplying isolated HF axes at exact settings."""

import json
from pathlib import Path

import numpy as np


def read_dataset(path):
    rows = json.loads((path / "summary.json").read_text(encoding="utf-8"))["rows"]
    return rows, np.load(path / "responses.npz")


def main():
    root = Path(__file__).resolve().parents[1] / "results"
    rows, joint = read_dataset(root / "pultec_hf")
    isolated, axes = read_dataset(root / "pultec_hf_exact_axes")
    with joint, axes:
        by_key = {(r["rate"], r["group"], r["boost_khz"] if r["group"] == "boost"
                   else r["cut_khz"]): axes[f"response_{r['index']:03d}"]
                  for r in isolated if r["group"] in ("boost", "cut")}
        results = []
        for row in rows:
            if row["group"] != "joint_holdout":
                continue
            rate = row["rate"]
            frequencies = joint[f"frequency_{rate}"]
            np.testing.assert_array_equal(frequencies, axes[f"frequency_{rate}"])
            band = (frequencies >= 1000) & (frequencies <= 18000)
            observed = joint[f"response_{row['index']:03d}"][band]
            predicted = (by_key[rate, "boost", row["boost_khz"]][band]
                         * by_key[rate, "cut", row["cut_khz"]][band])
            ratio = predicted / observed
            results.append(dict(row, max_db=float(np.max(np.abs(20 * np.log10(np.abs(ratio))))),
                                max_deg=float(np.max(np.abs(np.angle(ratio, deg=True))))))
    (root / "pultec_hf" / "exact-axes-probe.json").write_text(
        json.dumps({"band_hz": [1000, 18000], "rows": results}, indent=2) + "\n",
        encoding="utf-8")
    print(len(results), max(r["max_db"] for r in results), max(r["max_deg"] for r in results),
          sum(r["max_db"] <= 0.1 and r["max_deg"] <= 2 for r in results))


if __name__ == "__main__":
    main()
