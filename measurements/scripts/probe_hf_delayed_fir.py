"""Measure the cost and accuracy of a short fixed lookahead for HF realization."""
import json

import numpy as np

from model_pultec_hf_fir import HFFirModel, ROOT, controls, read_dataset


def make_taps(freq, target, rate, delay, count=128):
    # Continue smoothly to a real value at Nyquist to construct a real impulse.
    bins = np.fft.rfftfreq(8192, 1 / rate)
    knots = np.r_[0, freq, rate / 2]
    values = np.r_[1, target, abs(target[-1])]
    spectrum = np.interp(bins, knots, values.real) + 1j*np.interp(bins, knots, values.imag)
    impulse = np.fft.irfft(spectrum)
    taps = np.roll(impulse, delay)[:count].copy()
    taps[-16:] *= np.linspace(1, 0, 16)
    return taps


def main():
    model = HFFirModel(calibrated_cut=True, physical_boost=True)
    results = []
    for dataset in ("cut_holdout", "fractional"):
        rows, archive = read_dataset(ROOT / ("pultec_hf_" + dataset))
        with archive:
            for row in rows:
                rate, *settings = controls(row)
                freq = model.grids[rate]
                target = np.exp(model.log_target(rate, *settings))
                observed = archive[f"response_{row['index']:03d}"]
                band = (freq>=1000) & (freq<=18000)
                basis = model.basis(freq[band], rate)
                for delay in (0, 8, 32):
                    taps = np.column_stack([make_taps(freq, h, rate, delay) for h in target.T])
                    actual = (basis @ taps) * np.exp(2j*np.pi*freq[band]*delay/rate)[:,None]
                    projection = actual / target[band]
                    relative = actual / observed[band]
                    results.append(dict(dataset=dataset, settings=controls(row), delay=delay,
                                        projection_db=float(max(abs(20*np.log10(abs(projection))).flat)),
                                        db=float(max(abs(20*np.log10(abs(relative))).flat)),
                                        deg=float(max(abs(np.angle(relative,deg=True)).flat)),
                                        peak=float(max(abs(np.fft.rfft(taps,8192,axis=0)).flat))))
    for name in ("cut_holdout","fractional"):
        for delay in (0,8,32):
            subset = [r for r in results if r["dataset"]==name and r["delay"]==delay]
            print(name, delay, {k:round(max(r[k] for r in subset),4)
                                for k in ("projection_db","db","deg","peak")})
    (ROOT / "pultec_hf/delayed-fir.json").write_text(
        json.dumps(results,indent=2,allow_nan=False)+"\n",encoding="utf-8")


if __name__ == "__main__":
    main()
