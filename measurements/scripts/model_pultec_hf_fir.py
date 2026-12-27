"""Predict a causal real FIR from HF controls using only acquisition datasets."""

import argparse
import json
from itertools import product
from pathlib import Path

import numpy as np
from scipy.interpolate import PchipInterpolator

from probe_pultec_hf_exact_axes import read_dataset
from probe_pultec_hf_interaction import key, load
from probe_hf_boost_resonator import fit_physical_models, predict_physical_boost

ROOT = Path(__file__).resolve().parents[1] / "results"
RATES = (44100, 48000, 96000)
BOOST_FREQS = (3, 4, 5, 8, 10, 12, 16)
CUT_FREQS = (5, 10, 20)
AMOUNTS = (0, 2, 5, 10)
WIDTHS = (0, 5, 10)
TAPS = 128
RIDGE = 0.3
EDGE_WEIGHT = 0.05


def interpolate(nodes, values, value, axis=0):
    return (PchipInterpolator(nodes, values.real, axis=axis)(value)
            + 1j * PchipInterpolator(nodes, values.imag, axis=axis)(value))


class HFFirModel:
    """Run offline to prototype a coefficient map; predict returns taps × channels."""

    def __init__(self, root=ROOT, calibrated_cut=False, physical_boost=False):
        self.resonators = fit_physical_models(root) if physical_boost else None
        _, base, self.grids, neutral = load(root / "pultec_hf")
        _, axes, exact_grids, exact_neutral = load(root / "pultec_hf_exact_axes", exact=True)
        _, train, train_grids, train_neutral = load(root / "pultec_hf_interaction", training=True)
        if neutral != exact_neutral or neutral != train_neutral:
            raise ValueError("Neutral response differs between acquisition sessions")
        self.base = {k: v for k, v in base.items() if k[1] in ("boost", "cut")}
        self.cut_amounts = AMOUNTS
        if calibrated_cut:
            levels = (1, 3, 6, 7, 8, 9, 9.5)
            calibration, archive = read_dataset(root / "pultec_hf_cut_calibration")
            with archive:
                for row in calibration:
                    rate = row["rate"]
                    np.testing.assert_array_equal(self.grids[rate], archive[f"frequency_{rate}"])
                    if row["group"] == "neutral":
                        if row["sha256"] != neutral[rate]:
                            raise ValueError("Different calibration neutral")
                        continue
                    if row["group"] != "cut" or row["cut"] not in levels:
                        raise ValueError("Unexpected calibration row")
                    curve = archive[f"response_{row['index']:03d}"]
                    self.base[key(row)] = np.log(abs(curve)) + 1j*np.unwrap(np.angle(curve), axis=0)
            self.cut_amounts = sorted((*AMOUNTS, *levels))
        self.interactions = {}
        self.projections = {}
        for rate in RATES:
            freq = self.grids[rate]
            np.testing.assert_array_equal(freq, exact_grids[rate])
            np.testing.assert_array_equal(freq, train_grids[rate])
            for bf, cf in product(BOOST_FREQS, CUT_FREQS):
                boost = axes[rate, "boost", bf, 7, 3, 10, 0]
                self.interactions[rate, bf, cf] = [
                    train[rate, "joint_train", bf, 7, 3, cf, a]
                    - boost - self.base[rate, "cut", 8, 0, 5, cf, a]
                    for a in (2, 5)
                ]
            basis = self.basis(freq, rate)
            edge = EDGE_WEIGHT * self.basis(np.linspace(freq[-1], rate / 2, 257)[1:], rate)
            # Project deviations from unity, which is the explicit edge target and ridge centre.
            matrix = np.vstack((basis.real, basis.imag, RIDGE * np.eye(TAPS),
                                edge.real, edge.imag))
            self.projections[rate] = np.linalg.pinv(matrix)[:, :2 * len(freq)]

    @staticmethod
    def basis(freq, rate):
        return np.exp(-2j * np.pi * freq[:, None] * np.arange(TAPS) / rate)

    def log_target(self, rate, bf, boost, width, cf, cut):
        if rate not in RATES or bf not in BOOST_FREQS or cf not in CUT_FREQS:
            raise ValueError("Unsupported rate or frequency selector")
        if not all(0 <= value <= 10 for value in (boost, width, cut)):
            raise ValueError("Controls must be in [0, 10]")
        zero = np.zeros_like(self.base[rate, "boost", bf, 2, 0, 10, 0])
        boost_axis = np.stack([
            [zero, *[self.base[rate, "boost", bf, a, q, 10, 0] for a in AMOUNTS[1:]]]
            for q in WIDTHS
        ])
        boost_log = interpolate(WIDTHS, interpolate(AMOUNTS, boost_axis, boost, axis=1), width)
        if self.resonators is not None:
            curve = predict_physical_boost(self.resonators, rate, bf, boost, width, self.grids[rate])
            boost_log = (np.log(abs(curve)) + 1j*np.unwrap(np.angle(curve)))[:, None]
        cut_axis = np.stack([zero, *[self.base[rate, "cut", 8, 0, 5, cf, a]
                                    for a in self.cut_amounts[1:]]])
        cut_log = interpolate(self.cut_amounts, cut_axis, cut)
        low, high = self.interactions[rate, bf, cf]
        # Only B7/Q3 and A2/A5 are measured jointly. Outside those anchors the
        # correction is a hypothesis: linear above A5 and proportional to B.
        residual = low * (cut / 2) if cut < 2 else low + (high - low) * ((cut - 2) / 3)
        return boost_log + cut_log + (boost / 7) * residual

    def predict(self, rate, bf, boost, width, cf, cut):
        target = self.log_target(rate, bf, boost, width, cf, cut)
        delta = np.expm1(target)
        taps = self.projections[rate] @ np.vstack((delta.real, delta.imag))
        taps[0] += 1
        return taps


def controls(row):
    return row["rate"], row["boost_khz"], row["boost"], row["bandwidth"], row["cut_khz"], row["cut"]


def evaluate(model, dataset):
    rows, validation = read_dataset(ROOT / dataset)
    results = []
    with validation:
        for row in rows:
            rate, *_ = controls(row)
            freq = model.grids[rate]
            np.testing.assert_array_equal(freq, validation[f"frequency_{rate}"])
            band = (freq >= 1000) & (freq <= 18000)
            taps = model.predict(*controls(row))
            observed = validation[f"response_{row['index']:03d}"]
            target = np.exp(model.log_target(*controls(row))[band])
            realized = model.basis(freq[band], rate) @ taps
            ratio = realized / observed[band]
            mapping = target / observed[band]
            projection = realized / target
            results.append(dict(row,
                                max_db=float(np.max(np.abs(20 * np.log10(np.abs(ratio))))),
                                max_deg=float(np.max(np.abs(np.angle(ratio, deg=True)))),
                                mapping_max_db=float(np.max(np.abs(20 * np.log10(np.abs(mapping))))),
                                projection_max_db=float(np.max(np.abs(20 * np.log10(np.abs(projection))))),
                                fullband_peak=float(np.max(np.abs(np.fft.rfft(taps, 8192, axis=0))))))
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--calibrated-cut", action="store_true")
    parser.add_argument("--physical-boost", action="store_true")
    args = parser.parse_args()
    if args.physical_boost and not args.calibrated_cut:
        parser.error("--physical-boost requires --calibrated-cut")
    model = HFFirModel(calibrated_cut=args.calibrated_cut, physical_boost=args.physical_boost)
    if args.calibrated_cut:
        groups = {name: evaluate(model, "pultec_hf_" + name) for name in ("cut_holdout", "fractional")}
        for name, rows in groups.items():
            print(name, {field: max(row[field] for row in rows) for field in
                         ("max_db", "max_deg", "mapping_max_db", "projection_max_db")})
        filename = "model-physical-boost.json" if args.physical_boost else "model-cut-calibrated.json"
        (ROOT / "pultec_hf" / filename).write_text(
            json.dumps(groups, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        return
    results = evaluate(model, "pultec_hf_validation")
    fractional = evaluate(model, "pultec_hf_fractional")
    extremes = []
    for rate, bf, width, cf, boost, cut in product(
            RATES, BOOST_FREQS, (0, 10), CUT_FREQS, (0, 10), (0, 10)):
        taps = model.predict(rate, bf, boost, width, cf, cut)
        if boost == 0 and cut == 0:
            np.testing.assert_array_equal(taps[0], [1, 1])
            np.testing.assert_array_equal(taps[1:], 0)
        extremes.append(dict(rate=rate, boost_khz=bf, boost=boost, bandwidth=width,
                             cut_khz=cf, cut=cut,
                             fullband_peak=float(np.max(np.abs(np.fft.rfft(taps, 8192, axis=0))))))
    output = ROOT / "pultec_hf" / "model-fir-report.json"
    output.write_text(json.dumps(dict(taps=TAPS, ridge=RIDGE, edge_weight=EDGE_WEIGHT,
                                      band_hz=[1000, 18000], validation=results,
                                      fractional=fractional, extremes=extremes),
                                 indent=2, allow_nan=False) + "\n", encoding="utf-8")
    for group in ("boost", "cut", "joint_validation"):
        selected = [r for r in results if r["group"] == group]
        print(group, len(selected), "max dB", max(r["max_db"] for r in selected),
              "max deg", max(r["max_deg"] for r in selected),
              "mapping dB", max(r["mapping_max_db"] for r in selected),
              "projection dB", max(r["projection_max_db"] for r in selected),
              "peak", max(r["fullband_peak"] for r in selected))
    print("Extremes:", len(extremes), "peak", max(r["fullband_peak"] for r in extremes))
    nonneutral = [r for r in fractional if r["group"] != "neutral"]
    print("Fractional:", len(nonneutral), "max dB", max(r["max_db"] for r in nonneutral),
          "max deg", max(r["max_deg"] for r in nonneutral),
          "mapping dB", max(r["mapping_max_db"] for r in nonneutral),
          "projection dB", max(r["projection_max_db"] for r in nonneutral),
          "peak", max(r["fullband_peak"] for r in nonneutral))


if __name__ == "__main__":
    main()
