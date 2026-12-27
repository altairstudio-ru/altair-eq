"""Separate attenuation extrapolation from boost/width changes at 16/5 kHz."""
import json
import subprocess

import numpy as np

from analyze_pultec_hf_grid import read_audio
from probe_pultec_hf_exact_axes import read_dataset
from render_pultec_hf_grid import ROOT, REFERENCE, RENDERER, validate


def main():
    rate = 48000
    results = ROOT / "measurements/results"
    folder = ROOT / "measurements/renders/pultec_hf_crossed"
    folder.mkdir(exist_ok=True)
    rows, base = read_dataset(results / "pultec_hf")
    isolated, axes = read_dataset(results / "pultec_hf_exact_axes")
    validation, val = read_dataset(results / "pultec_hf_validation")
    training, train = read_dataset(results / "pultec_hf_interaction")
    def curve(rows, archive, **criteria):
        match, = [r for r in rows if r["rate"] == rate and all(r[k] == v for k,v in criteria.items())]
        return archive[f"response_{match['index']:03d}"]
    boost7 = curve(isolated, axes, group="boost", boost_khz=16)
    boost9 = curve(validation, val, group="boost", boost=9)
    cut5 = curve(rows, base, group="cut", cut_khz=5, cut=5)
    cut9 = curve(validation, val, group="cut", cut=9)
    j75 = curve(training, train, group="joint_train", boost_khz=16, cut_khz=5, cut=5)
    j99 = curve(validation, val, group="joint_validation", boost=9)
    source = ROOT / "measurements/signals/sweep_log_m36-48000-tail.wav"
    neutral_row, = [r for r in rows if r["group"] == "neutral" and r["rate"] == rate]
    neutral = read_audio(ROOT / f"measurements/renders/pultec_hf/{neutral_row['index']:03d}-48000-neutral.wav", rate)
    grid = base["frequency_48000"]
    bins = np.rint(grid * len(neutral) / rate).astype(int)
    neutral_fft = np.fft.rfft(neutral, axis=0)[bins]
    curves = {(7,5):j75, (9,9):j99}
    for boost, width, cut in ((7,3,9),(9,2,5)):
        wav = folder / f"b{boost}-q{width}-a{cut}.wav"
        if not (wav.exists() and wav.with_suffix(".json").exists()):
            subprocess.run([RENDERER, REFERENCE, source, wav, "0=0.167","1=0","2=0","3=1",
                        f"4={boost/10}",f"5={width/10}","6=0",f"7={cut/10}","8=0.5",
                        "9db=0","10=0.5","11=0","--require-latency=86"],check=True)
        validate(json.loads(wav.with_suffix(".json").read_text()),
                 dict(rate=rate,boost_khz=16,cut_khz=5,boost=boost,bandwidth=width,cut=cut))
        audio = read_audio(wav,rate)
        if audio.shape != neutral.shape:
            raise ValueError("Sweep length mismatch")
        curves[boost,cut] = np.fft.rfft(audio,axis=0)[bins] / neutral_fft
    band = (grid>=1000) & (grid<=18000)
    report = []
    residuals = {}
    for (boost, cut), joint in sorted(curves.items()):
        residual = joint / ((boost7 if boost==7 else boost9) * (cut5 if cut==5 else cut9))
        residuals[boost,cut] = np.log(residual[band])
        report.append(dict(boost=boost,cut=cut,interaction_db=float(np.max(abs(20*np.log10(abs(residual[band])))))))
    pivot = residuals[7,5]
    estimated = residuals[7,9] * residuals[9,5] * pivot.conj() / (abs(pivot)**2 + 1e-8)
    error = estimated - residuals[9,9]
    report = dict(cases=report, crossed_prediction_db=float(np.max(abs(error.real))*20/np.log(10)),
                  crossed_prediction_deg=float(np.max(abs(np.rad2deg(error.imag)))))
    # For a loaded divider, assume a separable correction in its denominator.
    loading = {key: -np.expm1(-value) for key, value in residuals.items()}
    pivot = loading[7,5]
    predicted_loading = loading[7,9] * loading[9,5] * pivot.conj() / (abs(pivot)**2 + 1e-8)
    error = -np.log1p(-predicted_loading) - residuals[9,9]
    report["denominator_prediction_db"] = float(np.max(abs(error.real))*20/np.log(10))
    report["denominator_prediction_deg"] = float(np.max(abs(np.rad2deg(error.imag))))
    print(json.dumps(report,indent=2))
    (results / "pultec_hf_validation/crossed.json").write_text(json.dumps(report,indent=2)+"\n")


if __name__ == "__main__":
    main()
