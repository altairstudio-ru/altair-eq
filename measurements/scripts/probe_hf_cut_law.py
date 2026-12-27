"""Screen scalar taper laws for the isolated HF attenuation control."""

import json
from pathlib import Path

import numpy as np
from scipy.interpolate import PchipInterpolator

from probe_pultec_hf_exact_axes import read_dataset

ROOT = Path(__file__).resolve().parents[1] / "results"
NODES = np.array([2., 5., 10.])


def mobius(amounts, transfer, warp):
    x = warp(amounts / 10)
    matrix = np.stack((np.broadcast_to(x, transfer.shape), -transfer * x), axis=-1)
    coefficients = (np.linalg.pinv(matrix) @ (transfer - 1)[..., None])[..., 0]
    a, b = np.moveaxis(coefficients, -1, 0)

    def evaluate(amount):
        x = warp(amount / 10)
        return (1 + x * a) / (1 + x * b)

    return evaluate


def error(predicted, measured):
    relative = predicted / measured
    return dict(db=float(np.max(np.abs(20 * np.log10(np.abs(relative))))),
                deg=float(np.max(np.abs(np.angle(relative, deg=True)))))


def main():
    training_rows, train = read_dataset(ROOT / "pultec_hf")
    nodes = {(r["rate"], r["cut_khz"], r["cut"]): r["index"]
             for r in training_rows if r["group"] == "cut"}
    variants = {
        **{f"power_{p}": (lambda x, p=p: x ** p)
           for p in (0.5, 1, 1.5, 2, 3, 4)},
        **{f"log_taper_{p}": (lambda x, p=p: np.expm1(p * x) / np.expm1(p))
           for p in (-4, -2, -1, 1, 2, 4, 6, 8)},
    }
    results = []
    with train:
        for dataset in ("pultec_hf_exact_axes", "pultec_hf_validation"):
            rows, observed = read_dataset(ROOT / dataset)
            with observed:
                for row in rows:
                    if row["group"] != "cut":
                        continue
                    rate, frequency, amount = (row[k] for k in ("rate", "cut_khz", "cut"))
                    freq = train[f"frequency_{rate}"]
                    np.testing.assert_array_equal(freq, observed[f"frequency_{rate}"])
                    band = (freq >= 1000) & (freq <= 18000)
                    h = np.stack([train[f"response_{nodes[rate, frequency, a]:03d}"][band]
                                  for a in NODES], axis=-1)
                    measured = observed[f"response_{row['index']:03d}"][band]
                    log_h = np.log(np.abs(h)) + 1j * np.unwrap(np.angle(h), axis=0)
                    log_h = np.concatenate((np.zeros_like(log_h[..., :1]), log_h), axis=-1)
                    x = [0, *NODES]
                    baseline = np.exp(PchipInterpolator(x, log_h.real, axis=-1)(amount)
                                      + 1j * PchipInterpolator(x, log_h.imag, axis=-1)(amount))
                    common = dict(dataset=dataset, rate=rate, cut_khz=frequency, cut=amount)
                    results.append(dict(common, method="pchip", **error(baseline, measured)))
                    for name, warp in variants.items():
                        model = mobius(NODES, h, warp)
                        training = error(np.stack([model(node) for node in NODES], axis=-1), h)
                        results.append(dict(common, method=name, training=training,
                                            **error(model(amount), measured)))
    (ROOT / "pultec_hf" / "cut-law-probe.json").write_text(
        json.dumps(dict(band_hz=[1000, 18000], rows=results), indent=2, allow_nan=False) + "\n",
        encoding="utf-8")
    for dataset in ("pultec_hf_exact_axes", "pultec_hf_validation"):
        for method in ("pchip", *variants):
            subset = [r for r in results if r["dataset"] == dataset and r["method"] == method]
            print(dataset, method, len(subset), round(max(r["db"] for r in subset), 4),
                  round(max(r["deg"] for r in subset), 4))


if __name__ == "__main__":
    main()
