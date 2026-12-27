"""Render a latency-aligned excerpt of the held-out strong setting."""
import json
import subprocess

import numpy as np
import soundfile as sf
from scipy.signal import lfilter

from model_hf_loaded import LoadedModel, make_taps
from render_pultec_hf_grid import LATENCY, REFERENCE, RENDERER, ROOT, validate


def main():
    directory = ROOT / "outputs/listening-hf-loaded"
    directory.mkdir(exist_ok=True)
    source = ROOT / "outputs/listening-stage8-20261117/audit/mix-input.wav"
    audio, rate = sf.read(source, always_2d=True)
    if rate != 44100:
        raise ValueError("Expected the original 44.1 kHz mix")
    raw = ROOT / "measurements/renders/pultec_hf_loaded_audio"
    raw.mkdir(exist_ok=True)
    quiet = raw / "input.wav"
    sf.write(quiet, audio * (10**(-36/20)/np.max(abs(audio))), rate, subtype="PCM_24")
    renders = []
    for name, b, a in (("neutral",0,0),("reference",9.5,9.5)):
        path = raw / (name + ".wav")
        subprocess.run([RENDERER, REFERENCE, quiet, path, "0=0.167","1=0","2=0",
                        "3=1","4="+str(b/10),"5=0.1","6=0.5","7="+str(a/10),
                        "8=0.5","9db=0","10=0.5","11=0","--require-latency=86"],check=True)
        validate(json.loads(path.with_suffix(".json").read_text()),
                 dict(rate=rate, boost_khz=16,boost=b,bandwidth=1,cut_khz=10,cut=a))
        render, sr = sf.read(path,always_2d=True)
        if sr != rate or render.shape != audio.shape:
            raise ValueError("Unexpected render format")
        renders.append(render)
    neutral, reference = renders
    model = LoadedModel()
    target = np.exp(model.log_target(rate,16,9.5,1,10,9.5))
    taps = [make_taps(model.grids[rate],h,rate,8) for h in target.T]
    candidate = np.column_stack([lfilter(h,[1],neutral[:,i]) for i,h in enumerate(taps)])
    aligned = [reference[LATENCY[rate]:-8],candidate[LATENCY[rate]+8:]]
    if not all(np.isfinite(x).all() for x in aligned):
        raise ValueError("Invalid samples")
    gain = 0.8 / max(np.max(abs(x)) for x in aligned)
    for name, data in zip(("reference","model"),aligned):
        sf.write(directory / (name+".wav"),gain*data,rate,subtype="PCM_24")


if __name__ == "__main__":
    main()
