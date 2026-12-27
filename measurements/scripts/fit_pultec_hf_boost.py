"""Fit a local rational control surface to isolated HF boost measurements."""

import json
from pathlib import Path

import numpy as np
from scipy.interpolate import PchipInterpolator

from probe_pultec_hf_exact_axes import read_dataset


def design(amount, bandwidth, response, warp, quadratic):
    x = warp(amount / 10)
    q = bandwidth / 10
    shape = np.ones_like(response)
    basis = [x * shape, x * q * shape, (1 - response) * q,
             -response * x, -response * x * q]
    if quadratic:
        basis.extend((x * q * q * shape, -response * x * q * q))
    return np.stack(basis, axis=-1)


def fit(controls, responses, warp, quadratic):
    matrix = np.stack([design(x, q, h, warp, quadratic)
                       for (x, q), h in zip(controls, responses)], axis=-2)
    target = responses.transpose(1, 2, 0) - 1
    return (np.linalg.pinv(matrix, rcond=1e-7) @ target[..., None])[..., 0]


def predict(coefficients, amount, bandwidth, warp):
    a, b, c, d, e, *extra = np.moveaxis(coefficients, -1, 0)
    x, q = warp(amount / 10), bandwidth / 10
    num, den = a + b * q, d + e * q
    if extra:
        num = num + extra[0] * q * q
        den = den + extra[1] * q * q
    return (1 + c * q + x * num) / (1 + c * q + x * den)


def errors(predicted, observed):
    relative = predicted / observed
    return dict(max_db=float(np.max(np.abs(20 * np.log10(np.abs(relative))))),
                max_deg=float(np.max(np.abs(np.angle(relative, deg=True)))))


def pchip(responses):
    h = responses.reshape(3, 3, *responses.shape[1:])
    log_h = np.log(np.abs(h)) + 1j * np.unwrap(np.angle(h), axis=2)
    log_h = np.concatenate((np.zeros_like(log_h[:1]), log_h))
    def interp(nodes, values, position):
        return (PchipInterpolator(nodes, values.real)(position)
                + 1j * PchipInterpolator(nodes, values.imag)(position))
    return np.exp(interp((0, 5, 10), interp((0, 2, 5, 10), log_h, 7), 3))


def main():
    root = Path(__file__).resolve().parents[1] / "results"
    measured, archive = read_dataset(root / "pultec_hf")
    validation, validation_archive = read_dataset(root / "pultec_hf_exact_axes")
    indexed = {(row["rate"], row["boost_khz"], row["boost"], row["bandwidth"]):
               row["index"] for row in measured if row["group"] == "boost"}
    controls = [(x, q) for x in (2, 5, 10) for q in (0, 5, 10)]
    configs = ([("power", amount) for amount in (1, 1.25, 1.5, 1.75, 2, 2.5, 3)]
               + [("exponential", amount) for amount in (1, 1.5, 2, 2.5, 3, 4)])
    results = []
    with archive, validation_archive:
        for row in validation:
            if row["group"] != "boost":
                continue
            rate, frequency = row["rate"], row["boost_khz"]
            grid = archive[f"frequency_{rate}"]
            np.testing.assert_array_equal(grid, validation_archive[f"frequency_{rate}"])
            band = (grid >= 1000) & (grid <= 18000)
            responses = np.stack([archive[f"response_{indexed[rate, frequency, x, q]:03d}"][band]
                                  for x, q in controls])
            observed = validation_archive[f"response_{row['index']:03d}"][band]
            results.append(dict(rate=rate, boost_khz=frequency, method="pchip",
                                **errors(pchip(responses), observed)))
            for method, amount in configs:
                if method == "power":
                    def warp(x):
                        return x ** amount
                else:
                    def warp(x):
                        return np.expm1(amount * x) / np.expm1(amount)
                for quadratic in (False, True):
                    coeff = fit(controls, responses, warp, quadratic)
                    fitted = np.stack([predict(coeff, x, q, warp) for x, q in controls])
                    predicted = predict(coeff, row["boost"], row["bandwidth"], warp)
                    results.append(dict(rate=rate, boost_khz=frequency, method=method,
                                        amount=amount, quadratic=quadratic,
                                        training=errors(fitted, responses),
                                        **errors(predicted, observed)))
    output = root / "pultec_hf" / "boost-fit-probe.json"
    output.write_text(json.dumps(dict(band_hz=[1000, 18000], rows=results), indent=2) + "\n",
                      encoding="utf-8")
    variants = [("pchip", None, None)] + [
        (method, amount, quadratic) for method, amount in configs for quadratic in (False, True)]
    for method, amount, quadratic in variants:
        subset = [r for r in results if (r["method"], r.get("amount"), r.get("quadratic"))
                  == (method, amount, quadratic)]
        print(method, amount, quadratic, round(max(r["max_db"] for r in subset), 5),
              round(max(r["max_deg"] for r in subset), 5),
              sum(r["max_db"] <= 0.1 and r["max_deg"] <= 2 for r in subset), "/", len(subset))


if __name__ == "__main__":
    main()
