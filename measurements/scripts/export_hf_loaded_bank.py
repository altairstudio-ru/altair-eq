"""Export the accepted eight-sample HF control law and independent FIR fixtures."""
import hashlib
import json
import struct
from pathlib import Path

import numpy as np
from scipy.interpolate import PchipInterpolator

from model_hf_loaded import LoadedModel, make_taps
from model_pultec_hf_fir import RATES, BOOST_FREQS, CUT_FREQS, AMOUNTS, WIDTHS

ROOT = Path(__file__).resolve().parents[2]


def doubles(stream, data):
    values = np.asarray(data, dtype="<f8")
    if not np.isfinite(values).all():
        raise ValueError("Nonfinite bank value")
    stream.write(values.tobytes())


def main():
    model = LoadedModel()
    bank = ROOT / "dsp/data/hf-v1.bin"
    bank.parent.mkdir(exist_ok=True)
    temp = bank.with_suffix(".tmp")
    with temp.open("wb") as out:
        out.write(b"ALTHF001")
        for rate in RATES:
            freq = model.grids[rate]
            out.write(struct.pack("<I",len(freq)))
            doubles(out,freq)
            for bf in BOOST_FREQS:
                gain, center, q = np.moveaxis(np.exp(model.resonators[rate,bf]), -1, 0)
                levels = np.array(AMOUNTS[1:])
                damping = center/q
                by_amount = np.polyfit(levels/10, damping.mean(axis=1), 2)
                by_width = np.polyfit(WIDTHS, damping.mean(axis=0)-damping.mean(), 2)
                doubles(out, np.r_[np.mean(gain/levels[:,None]**2), center.mean(), by_amount, by_width])
            for cf in CUT_FREQS:
                nodes = [model.base[rate,"cut",8,0,5,cf,a] for a in model.cut_amounts[1:]]
                curve = np.stack([np.zeros_like(nodes[0]), *nodes])
                slopes = [PchipInterpolator(model.cut_amounts,x).derivative()(model.cut_amounts)
                          for x in (curve.real, curve.imag)]
                doubles(out,np.stack([curve.real,curve.imag,*slopes],axis=-1))
            for bf in BOOST_FREQS:
                for cf in CUT_FREQS:
                    curve = model.loading[rate,bf,cf]
                    doubles(out,np.stack([curve.real,curve.imag],axis=-1))
    temp.replace(bank)
    cases = []
    for rate in RATES:
        for settings in ((3,0,0,5,0),(4,2.5,8,5,6),(10,7.5,4,20,5.5),(16,9.5,1,10,9.5),
                         (8,1.25,9,5,0),(5,0,5,10,8.5),(12,10,10,20,10)):
            target = np.exp(model.log_target(rate,*settings))
            taps = np.column_stack([make_taps(model.grids[rate],h,rate,8) for h in target.T])
            cases.append(dict(controls=[rate,*settings], taps=taps.tolist()))
    report = {"bank_sha256":hashlib.sha256(bank.read_bytes()).hexdigest(),"cases":cases}
    (ROOT / "measurements/results/pultec_hf/hf-bank-fixtures.json").write_text(
        json.dumps(report, separators=(",",":"),allow_nan=False)+"\n", encoding="utf-8")
    print(bank.stat().st_size,report["bank_sha256"],len(cases))


if __name__ == "__main__":
    main()
