"""Audit the delayed loaded HF model across selector pairs and control values."""

import argparse
from itertools import product
import json

import numpy as np

from model_hf_loaded import LoadedModel
from model_pultec_hf_fir import BOOST_FREQS, CUT_FREQS, RATES, ROOT
from probe_hf_delayed_fir import make_taps


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--random", type=int, default=8, help="extra points per selector pair")
    args = parser.parse_args()
    if args.random < 0:
        parser.error("--random must not be negative")
    model = LoadedModel()
    rng = np.random.default_rng(1527)
    levels = (0, 0.01, 2, 5, 7.5, 10)
    widths = (0, 2, 5, 7.5, 10)
    grid = tuple(product(levels, widths, levels))
    delay, fft_size = 8, 8192
    neutral_count = 0
    worst = {}
    errors = []
    summaries = []
    for rate, bf, cf in product(RATES, BOOST_FREQS, CUT_FREQS):
        freq = model.grids[rate]
        frequencies = np.fft.rfftfreq(fft_size, 1 / rate)
        outside = frequencies > freq[-1]
        points = (*grid, *rng.uniform(0, 10, (args.random, 3)).tolist())
        pair = {"rate": rate, "boost_khz": bf, "cut_khz": cf, "passed": 0,
                "fullband_peak": -1, "above_measured_peak": -1}
        for boost, width, cut in points:
            setting = {"rate": rate, "boost_khz": bf, "boost": boost, "bandwidth": width,
                       "cut_khz": cf, "cut": cut}
            try:
                target = np.exp(model.log_target(rate, bf, boost, width, cf, cut))
                if not np.isfinite(target).all() or not (np.abs(target) > 0).all():
                    raise ValueError("Nonfinite or zero target")
                taps = np.column_stack([make_taps(freq, h, rate, delay) for h in target.T])
                if taps.shape != (128, 2) or not np.isrealobj(taps) or not np.isfinite(taps).all():
                    raise ValueError("Invalid causal real taps")
                if boost == cut == 0:
                    expected = np.zeros_like(taps)
                    expected[delay] = 1
                    np.testing.assert_array_equal(taps, expected)
                    neutral_count += 1
                spectrum = np.abs(np.fft.rfft(taps, fft_size, axis=0))
                peaks = {"fullband_peak": float(spectrum.max()),
                         "above_measured_peak": float(spectrum[outside].max())}
                for name, value in peaks.items():
                    pair[name] = max(pair[name], value)
                    if name not in worst or value > worst[name]["linear"]:
                        search = spectrum if name == "fullband_peak" else spectrum[outside]
                        axis = frequencies if name == "fullband_peak" else frequencies[outside]
                        index = np.unravel_index(search.argmax(), search.shape)
                        worst[name] = dict(setting, linear=value, db=float(20 * np.log10(value)),
                                           hz=float(axis[index[0]]), channel=int(index[1]))
                pair["passed"] += 1
            except (ValueError, AssertionError, FloatingPointError) as exc:
                errors.append(dict(setting, error=str(exc)))
        summaries.append(pair)
        print(rate, bf, cf, pair["passed"], "/", len(points),
              round(pair["fullband_peak"], 5), round(pair["above_measured_peak"], 5), flush=True)
    output = ROOT / "pultec_hf" / "loaded-domain.json"
    output.write_text(
        json.dumps(dict(delay=delay, taps=128, fft_size=fft_size,
                        levels=levels, widths=widths, random_per_pair=args.random,
                        tested=len(summaries) * (len(grid) + args.random), neutral=neutral_count,
                        worst=worst, pairs=summaries, errors=errors), indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(dict(worst=worst, errors=len(errors), neutral=neutral_count)), flush=True)
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
