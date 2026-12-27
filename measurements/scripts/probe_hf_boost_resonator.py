"""Compare stable, minimum-phase boost resonators with isolated HF measurements."""

from itertools import product
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.optimize import least_squares

from probe_pultec_hf_exact_axes import read_dataset

ROOT = Path(__file__).resolve().parents[1] / "results"
AMOUNTS = (2, 5, 10)
WIDTHS = (0, 5, 10)


def transfer(s, coordinates, variant):
    values = np.exp(coordinates)
    if variant == "resonator":
        gain, center, q = values
        return 1 + gain * s / (s * s + center / q * s + center * center)
    center_pole, q_pole, center_zero, q_zero, gain = values
    return gain * (s * s + center_zero / q_zero * s + center_zero ** 2) / (
        s * s + center_pole / q_pole * s + center_pole ** 2)


def fit(s, observed, variant):
    peak = np.argmax(np.abs(observed))
    center = s[peak].imag
    params = [max((abs(observed[peak]) - 1) * center, 1e-5), center, 1]

    def solve(model, initial):
        def residual(params):
            relative = transfer(s, params, model) / observed - 1
            return np.r_[relative.real, relative.imag]
        initial = np.log(initial)
        result = least_squares(residual, initial, bounds=(initial - 5, initial + 5),
                               max_nfev=100)
        if not result.success:
            raise ValueError(result.message)
        return result.x

    first = solve("resonator", params)
    if variant == "resonator":
        return first
    gain, center, q = np.exp(first)
    return solve("pole_zero", [center, q, center, center / (center / q + gain), 1])


def errors(predicted, observed):
    relative = predicted / observed
    return dict(db=float(np.max(np.abs(20 * np.log10(np.abs(relative))))),
                deg=float(np.max(np.abs(np.angle(relative, deg=True)))))


def coordinate(freq, nominal_hz, rate, warp):
    if warp:
        return 1j * np.tan(np.pi * freq / rate) / np.tan(np.pi * nominal_hz / rate)
    return 1j * freq / nominal_hz


def physical_controls(lattice, amount, width, power=1, width_quadratic=True):
    gain, center, quality = np.moveaxis(np.exp(lattice), -1, 0)
    amounts = np.asarray(AMOUNTS)
    predicted_gain = np.mean(gain / amounts[:, None] ** 2) * amount ** 2
    damping = center / quality
    # A shared gain taper and additive damping from the amount and width controls.
    # The sparse quadratic can extrapolate to negative damping below the smallest
    # measured boost. Hold damping at that anchor while gain still tapers to zero.
    damping_amount = np.polyval(np.polyfit((amounts / 10) ** power, damping.mean(axis=1), 2),
                                (max(amount, AMOUNTS[0]) / 10) ** power)
    width_values = damping.mean(axis=0) - damping.mean()
    damping_width = (np.polyval(np.polyfit(WIDTHS, width_values, 2), width)
                     if width_quadratic else PchipInterpolator(WIDTHS, width_values)(width))
    predicted_damping = damping_amount + damping_width
    predicted_center = np.mean(center)
    if predicted_damping <= 0:
        raise ValueError("Nonpositive predicted damping")
    return np.array([np.log(predicted_gain) if amount else -np.inf,
                     np.log(predicted_center), np.log(predicted_center / predicted_damping)])


def fit_physical_models(root=ROOT):
    """Return training-only resonator coordinates by (sample rate, selector in kHz)."""
    rows, archive = read_dataset(root / "pultec_hf")
    nodes = {}
    with archive:
        for row in rows:
            if row["group"] != "boost":
                continue
            rate, nominal, amount, width = (row[k] for k in
                                            ("rate", "boost_khz", "boost", "bandwidth"))
            freq = archive[f"frequency_{rate}"]
            band = (freq >= 100) & (freq <= 18000)
            measured = archive[f"response_{row['index']:03d}"][band, 0][::4]
            s = coordinate(freq[band][::4], nominal * 1000, rate, False)
            nodes.setdefault((rate, nominal), {})[amount, width] = fit(s, measured, "resonator")
    return {key: np.asarray([[group[amount, width] for width in WIDTHS]
                            for amount in AMOUNTS]) for key, group in nodes.items()}


def predict_physical_boost(models, rate, nominal, amount, width, freq):
    """Evaluate the research prototype in the linear analog coordinate."""
    if not 0 <= amount <= 10 or not 0 <= width <= 10:
        raise ValueError("Boost and bandwidth must be in [0, 10]")
    if amount == 0:
        return np.ones_like(freq, dtype=complex)
    params = physical_controls(models[rate, nominal], amount, width)
    return transfer(coordinate(freq, nominal * 1000, rate, False), params, "resonator")


def main():
    rows, training = read_dataset(ROOT / "pultec_hf")
    models, results = {}, []
    methods = list(product(("resonator", "pole_zero"), (False, True)))
    with training:
        for row in rows:
            if row["group"] != "boost":
                continue
            rate, nominal, amount, width = (row[k] for k in ("rate", "boost_khz", "boost", "bandwidth"))
            freq = training[f"frequency_{rate}"]
            response = training[f"response_{row['index']:03d}"]
            # The two channels duplicate the same reference. Use ch 0 to fit, score both.
            fit_band = (freq >= 100) & (freq <= 18000)
            band = (freq >= 1000) & (freq <= 18000)
            for variant, warp in methods:
                s = coordinate(freq, nominal * 1000, rate, warp)
                params = fit(s[fit_band][::4], response[fit_band, 0][::4], variant)
                models[rate, nominal, amount, width, variant, warp] = params
                results.append(dict(dataset="training", rate=rate, boost_khz=nominal,
                                    boost=amount, bandwidth=width, variant=variant, warp=warp,
                                    **errors(transfer(s[band], params, variant)[:, None], response[band])))

    for dataset in ("pultec_hf_exact_axes", "pultec_hf_validation"):
        rows, archive = read_dataset(ROOT / dataset)
        with archive:
            for row in rows:
                if row["group"] != "boost":
                    continue
                rate, nominal, amount, width = (row[k] for k in
                                                ("rate", "boost_khz", "boost", "bandwidth"))
                freq = archive[f"frequency_{rate}"]
                band = (freq >= 1000) & (freq <= 18000)
                observed = archive[f"response_{row['index']:03d}"][band]
                for variant, warp in methods:
                    lattice = np.array([[models[rate, nominal, b, q, variant, warp]
                                         for q in WIDTHS] for b in AMOUNTS])
                    params = PchipInterpolator(WIDTHS, PchipInterpolator(
                        AMOUNTS, lattice)(amount))(width)
                    s = coordinate(freq[band], nominal * 1000, rate, warp)
                    results.append(dict(dataset=dataset, rate=rate, boost_khz=nominal,
                                        boost=amount, bandwidth=width, variant=variant, warp=warp,
                                        **errors(transfer(s, params, variant)[:, None], observed)))
                    if variant == "resonator" and not warp:
                        for power, quadratic in ((1, False), (1, True), (2, False)):
                            params = physical_controls(lattice, amount, width, power, quadratic)
                            results.append(dict(dataset=dataset, rate=rate, boost_khz=nominal,
                                                boost=amount, bandwidth=width,
                                                variant=f"physical_{power}_{quadratic}", warp=False,
                                                **errors(transfer(s, params, variant)[:, None], observed)))
    (ROOT / "pultec_hf" / "boost-resonator-probe.json").write_text(
        json.dumps(dict(band_hz=[1000, 18000], rows=results), indent=2, allow_nan=False) + "\n",
        encoding="utf-8")
    for dataset in ("training", "pultec_hf_exact_axes", "pultec_hf_validation"):
        physical = [(f"physical_{power}_{quadratic}", False)
                    for power, quadratic in ((1, False), (1, True), (2, False))]
        for variant, warp in methods + physical:
            subset = [r for r in results if (r["dataset"], r["variant"], r["warp"])
                      == (dataset, variant, warp)]
            if subset:
                print(dataset, variant, warp, len(subset), round(max(r["db"] for r in subset), 4),
                      round(max(r["deg"] for r in subset), 4))


if __name__ == "__main__":
    main()
