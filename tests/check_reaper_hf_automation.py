"""Compare matched REAPER exports and stereo track captures for the 4 s HF probe.

Left: 6 kHz, right: 100 Hz. HF Boost rises 2 to 8 over 3 s, or reaches
8 at 1.5 s then returns to 2 at 3 s with --turn. Final second holds.
"""
import argparse
import numpy as np
import soundfile as sf


def levels(path):
    x, rate = sf.read(path, always_2d=True)
    if x.shape[1] != 2 or len(x) < int(3.85 * rate):
        raise ValueError(f"{path}: expected at least 3.85 s stereo")
    if not np.isfinite(x).all() or abs(x).max() >= 1:
        raise ValueError(f"{path}: invalid samples or clipping")
    # 150 ms windows, every 50 ms, excluding transport start and stop.
    windows = np.stack([x[i * rate // 20:(i + 3) * rate // 20] for i in range(2, 75)])
    rms = np.sqrt(np.mean(windows ** 2, axis=1))
    if rms.min() < 1e-5:
        raise ValueError(f"{path}: silent window")
    return rate, 20 * np.log10(rms)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export")
    parser.add_argument("capture")
    parser.add_argument("--turn", action="store_true")
    args = parser.parse_args()
    rate, ref = levels(args.export)
    other_rate, live = levels(args.capture)
    if rate != other_rate:
        raise ValueError("Mismatched sample rates")
    error = abs(ref - live)
    peak = error.max(axis=0)
    end = error[-10:].max()
    print(f"{rate} Hz, peak error L/R {peak[0]:.4f}/{peak[1]:.4f} dB, hold {end:.4f} dB")
    for curve in (ref[:, 0], live[:, 0]):
        if np.max(np.abs(np.diff(curve))) > 1.0:
            raise SystemExit("Abrupt level step during continuous automation")
        for midpoint in ([0.75, 2.25] if args.turn else [1.5]):
            delta = curve[round((midpoint - 0.175) / 0.05)] - curve[0]
            if not 1.0 < delta < 5.5:
                raise SystemExit("Missing intermediate HF level")
        if curve.max() - curve[0] < 6 or (args.turn and curve.max() - curve[-1] < 6):
            raise SystemExit("Missing HF excursion")
        if not args.turn and curve[-1] - curve[0] < 6:
            raise SystemExit("Missing sustained boost")
    # Engineering regression limits for this probe, not perceptual thresholds.
    if peak[0] > 0.5 or peak[1] > 0.1 or end > 0.1:
        raise SystemExit("Live automation diverges from export")


if __name__ == "__main__":
    main()
