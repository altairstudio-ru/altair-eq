"""Estimate causal FIR capacity at measured joint settings, independent of control mapping."""
import argparse
import json
from pathlib import Path

import numpy as np

from probe_pultec_hf_exact_axes import read_dataset


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ridge", type=float, default=0.3)
    parser.add_argument("--edge-weight", type=float, default=0.0,
                        help="Weight of unity-response anchors above the last measured frequency")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1] / "results/pultec_hf_validation"
    rows, archive = read_dataset(root)
    results = []
    with archive:
        for row in rows:
            if row["group"] != "joint_validation":
                continue
            rate = row["rate"]
            freq = archive[f"frequency_{rate}"]
            h = archive[f"response_{row['index']:03d}"]
            basis = np.exp(-2j * np.pi * freq[:, None] * np.arange(128) / rate)
            edge_freq = np.linspace(freq[-1], rate / 2, 257)[1:]
            edge = args.edge_weight * np.exp(-2j * np.pi * edge_freq[:, None] * np.arange(128) / rate)
            train = np.arange(len(freq)) % 2 == 0
            test = ~train & (freq >= 1000) & (freq <= 18000)
            channel_errors = []
            for target in h.T:
                matrix = basis[train] / target[train, None]
                coeff = np.linalg.lstsq(
                    np.vstack((matrix.real, matrix.imag, args.ridge * np.eye(128), edge.real, edge.imag)),
                    np.r_[np.ones(train.sum()), np.zeros(train.sum() + 128),
                          np.full(len(edge), args.edge_weight), np.zeros(len(edge))], rcond=None)[0]
                ratio = (basis[test] @ coeff) / target[test]
                channel_errors.append([np.max(abs(20*np.log10(abs(ratio)))),
                                       np.max(abs(np.angle(ratio, deg=True))),
                                       np.max(abs(np.fft.rfft(coeff, 8192)))])
            db, deg, peak = np.max(channel_errors, axis=0)
            results.append(dict(rate=rate, boost=row["boost"], db=db, deg=deg, fullband_peak=peak))
    print(json.dumps(results, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
