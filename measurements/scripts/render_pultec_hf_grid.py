"""Render the HF reference grid and check host parameter readback."""

import argparse
import json
from pathlib import Path
import subprocess

from build_pultec_hf_grid import BOOST_FREQUENCIES_KHZ, CUT_FREQUENCIES_KHZ, rows


ROOT = Path(__file__).resolve().parents[2]
REFERENCE = Path("C:/Program Files/Common Files/VST3/uaudio_pultec_eqp-1a.vst3")
RENDERER = ROOT / "build-tools/vst3render_artefacts/Release/vst3render.exe"
LATENCY = {44100: 86, 48000: 86, 96000: 118}


def dataset_name(exact_axes, interaction, validation=False, fractional=False, cut_calibration=False,
                 cut_holdout=False, loaded_holdout=False):
    if loaded_holdout:
        return "pultec_hf_loaded_holdout"
    if cut_holdout:
        return "pultec_hf_cut_holdout"
    if cut_calibration:
        return "pultec_hf_cut_calibration"
    if fractional:
        return "pultec_hf_fractional"
    if validation:
        return "pultec_hf_validation"
    if interaction:
        return "pultec_hf_interaction"
    return "pultec_hf_exact_axes" if exact_axes else "pultec_hf"


def acquisition_rows(exact_axes, interaction=False, validation=False, fractional=False, cut_calibration=False,
                     cut_holdout=False, loaded_holdout=False):
    for row in rows():
        if loaded_holdout:
            if row["group"] == "neutral":
                yield row
                points = ((4, 2.5, 8, 5, 6), (10, 7.5, 4, 20, 5.5), (16, 9.5, 1, 10, 9.5))
                for bf, boost, q, cf, cut in points:
                    yield dict(row, group="joint_loaded_holdout", boost_khz=bf, boost=boost,
                               bandwidth=q, cut_khz=cf, cut=cut)
        elif cut_holdout:
            if row["group"] == "neutral":
                yield row
                for frequency, amount in ((20, 3.5), (10, 6.5), (5, 8.5)):
                    yield dict(row, group="cut", cut_khz=frequency, cut=amount)
        elif cut_calibration:
            if row["group"] == "neutral":
                yield row
                for frequency in CUT_FREQUENCIES_KHZ:
                    for amount in (1, 3, 6, 7, 8, 9, 9.5):
                        yield dict(row, group="cut", cut_khz=frequency, cut=amount)
        elif fractional:
            if row["group"] == "neutral":
                yield row
                for bf, boost, q, cf, cut in ((5, 4.5, 6.5, 10, 3.5), (12, 8.5, 1.5, 5, 8.5)):
                    yield dict(row, group="joint_fractional", boost_khz=bf, boost=boost,
                               bandwidth=q, cut_khz=cf, cut=cut)
        elif validation:
            if row["group"] == "neutral":
                yield row
                for bf, boost, q, cf, cut in ((3, 3, 7, 20, 3), (8, 6, 6, 10, 7), (16, 9, 2, 5, 9)):
                    yield dict(row, group="boost", boost_khz=bf, boost=boost, bandwidth=q)
                    yield dict(row, group="cut", cut_khz=cf, cut=cut)
                    yield dict(row, group="joint_validation", boost_khz=bf, boost=boost,
                               bandwidth=q, cut_khz=cf, cut=cut)
        elif interaction:
            if row["group"] == "neutral":
                yield row
            elif row["group"] == "joint_holdout":
                for cut in (2, 5):
                    yield dict(row, group="joint_train", cut=cut)
        elif not exact_axes:
            yield row
        elif row["group"] == "neutral":
            yield row
        elif row["group"] == "boost" and row["boost"] == 5 and row["bandwidth"] == 5:
            yield dict(row, boost=7, bandwidth=3)
        elif row["group"] == "cut" and row["cut"] == 5:
            yield dict(row, cut=4)


def validate(report, row):
    if (report["plugin_version"] != "1.2.16"
            or report["sample_rate_hz"] != row["rate"]
            or report["latency_samples_reported"] != LATENCY[row["rate"]]
            or report["latency_compensated"]):
        raise ValueError(f"Unexpected reference version, sample rate or latency: {row}")
    params = {p["index"]: p["text"].strip() for p in report["parameters"]}
    expected = {0: 30, 1: 0, 2: 0, 3: row["boost_khz"], 4: row["boost"],
                5: row["bandwidth"], 6: row["cut_khz"], 7: row["cut"], 9: 0}
    for index, value in expected.items():
        if float(params[index].split()[0]) != value:
            raise ValueError(f"Parameter {index}: expected {value}, got {params[index]}")
    for index, value in ((8, "In"), (10, "On"), (11, "Off")):
        if params[index] != value:
            raise ValueError(f"Parameter {index}: expected {value}, got {params[index]}")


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
    args = parser.parse_args()
    selection = (args.exact_axes, args.interaction, args.validation, args.fractional,
                 args.cut_calibration, args.cut_holdout, args.loaded_holdout)
    output = ROOT / "measurements/renders" / dataset_name(*selection)
    output.mkdir(parents=True, exist_ok=True)
    for index, row in enumerate(list(acquisition_rows(*selection))[:args.limit]):
        rate = row["rate"]
        stem = output / f"{index:03d}-{rate}-{row['group']}"
        wav, report = stem.with_suffix(".wav"), stem.with_suffix(".json")
        if report.is_file() and wav.is_file():
            validate(json.loads(report.read_text(encoding="utf-8")), row)
            continue
        boost_frequency = BOOST_FREQUENCIES_KHZ.index(row["boost_khz"]) / 6
        cut_frequency = CUT_FREQUENCIES_KHZ.index(row["cut_khz"]) / 2
        signal = ROOT / f"measurements/signals/sweep_log_m36-{rate}-tail.wav"
        print(f"{index + 1}: {stem.name}", flush=True)
        subprocess.run(
            [str(RENDERER), str(REFERENCE), str(signal), str(wav),
             "0=0.167", "1=0", "2=0", f"3={boost_frequency}", f"4={row['boost']/10}",
             f"5={row['bandwidth']/10}", f"6={cut_frequency}", f"7={row['cut']/10}",
             "8=0.5", "9db=0", "10=0.5", "11=0", f"--require-latency={LATENCY[rate]}"],
            check=True,
        )
        validate(json.loads(report.read_text(encoding="utf-8")), row)


if __name__ == "__main__":
    main()
