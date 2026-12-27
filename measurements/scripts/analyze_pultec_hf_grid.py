"""Extract complex HF responses relative to the neutral sweep at each rate."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import soundfile as sf

from render_pultec_hf_grid import LATENCY, ROOT, acquisition_rows, dataset_name, validate


def read_audio(path, rate):
    audio, actual_rate = sf.read(path, always_2d=True)
    if actual_rate != rate or not np.isfinite(audio).all() or np.max(np.abs(audio)) >= 1:
        raise ValueError(f"Unexpected sample rate, clipped or invalid audio: {path}")
    return audio


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--exact-axes", action="store_true")
    mode.add_argument("--interaction", action="store_true")
    mode.add_argument("--validation", action="store_true")
    mode.add_argument("--fractional", action="store_true")
    mode.add_argument("--cut-calibration", action="store_true")
    mode.add_argument("--cut-holdout", action="store_true")
    mode.add_argument("--loaded-holdout", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    selection = (args.exact_axes, args.interaction, args.validation, args.fractional,
                 args.cut_calibration, args.cut_holdout, args.loaded_holdout)
    dataset = dataset_name(*selection)
    if args.output is None:
        args.output = ROOT / "measurements/results" / dataset
    args.output.mkdir(parents=True, exist_ok=True)
    path = ROOT / "measurements/renders" / dataset
    results = []
    spectra = {}
    inputs = {}
    for index, row in enumerate(list(acquisition_rows(*selection))[:args.limit]):
        rate = row["rate"]
        stem = path / f"{index:03d}-{rate}-{row['group']}"
        report = json.loads(stem.with_suffix(".json").read_text(encoding="utf-8"))
        validate(report, row)
        if report["latency_samples_reported"] != LATENCY[rate]:
            raise ValueError(f"Unexpected reported latency: {stem}")
        wav = stem.with_suffix(".wav")
        audio = read_audio(wav, rate)
        fft = np.fft.rfft(audio, axis=0)
        if row["group"] == "neutral":
            source_path = ROOT / f"measurements/signals/sweep_log_m36-{rate}-tail.wav"
            source = read_audio(source_path, rate)
            if source.shape != audio.shape:
                raise ValueError(f"Reference sweep shape mismatch: {stem}")
            frequency = np.fft.rfftfreq(len(audio), 1 / rate)
            ceiling = min(22000, 0.43 * rate)
            sample_points = np.union1d(np.geomspace(20, ceiling, 2048),
                                       np.arange(10000, ceiling, 10))
            band = np.unique(np.searchsorted(frequency, sample_points))
            band = band[frequency[band] <= ceiling]
            base = fft[band]
            dry = np.fft.rfft(source, axis=0)[band]
            if np.min(np.abs(base)) <= 1e-8 or np.min(np.abs(dry)) <= 1e-8:
                raise ValueError(f"Insufficient excitation: {stem}")
            delay_correction = np.exp(2j * np.pi * frequency[band] * LATENCY[rate] / rate)
            spectra[f"frequency_{rate}"] = frequency[band]
            spectra[f"neutral_{rate}"] = base / dry * delay_correction[:, None]
            inputs[rate] = dict(
                source=source_path.relative_to(ROOT).as_posix(),
                sha256=hashlib.sha256(source_path.read_bytes()).hexdigest(),
                channels=audio.shape[1],
                samples=len(audio),
                frequency_hz=[float(frequency[band[0]]), float(frequency[band[-1]])],
            )
            neutral_audio, neutral_fft = audio, base
        elif audio.shape != neutral_audio.shape or np.array_equal(audio, neutral_audio):
            raise ValueError(f"HF settings produced unchanged or invalid audio: {stem}")
        ratio = fft[band] / neutral_fft
        gain = 20 * np.log10(np.abs(ratio))
        if not np.isfinite(gain).all():
            raise ValueError(f"Invalid response: {stem}")
        min_db, max_db = float(gain.min()), float(gain.max())
        if row["group"] == "boost" and max_db < 0.1:
            raise ValueError(f"No measurable boost: {stem}")
        if row["group"] == "cut" and min_db > -0.1:
            raise ValueError(f"No measurable attenuation: {stem}")
        spectra[f"response_{index:03d}"] = ratio
        results.append(dict(row, index=index, min_db=min_db, max_db=max_db,
                            sha256=hashlib.sha256(wav.read_bytes()).hexdigest()))
    np.savez_compressed(args.output / "responses.npz", **spectra)
    (args.output / "summary.json").write_text(
        json.dumps({"schema": "altair-eq.pultec-hf-response/1", "inputs": inputs,
                    "rows": results}, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Analyzed {len(results)} responses")


if __name__ == "__main__":
    main()
