"""Evaluate the fixed loaded-resonator control law through causal FIR realizations."""
import json

import numpy as np

from model_pultec_hf_fir import HFFirModel, ROOT, controls, interpolate, read_dataset
from probe_hf_boost_resonator import physical_controls
from probe_hf_delayed_fir import make_taps
from probe_hf_loaded_resonator import divide, metric
from probe_pultec_hf_interaction import load


class LoadedModel(HFFirModel):
    def __init__(self):
        super().__init__(calibrated_cut=True, physical_boost=True)
        _, axes, _, _ = load(ROOT / "pultec_hf_exact_axes", exact=True)
        self.loading = {}
        for (rate, bf, cf), residuals in self.interactions.items():
            ref = np.exp(axes[rate, "boost", bf, 7, 3, 10, 0])
            on_cut = ref * np.exp(residuals)
            load_at_nodes = divide(ref - on_cut, on_cut - 1)
            features = 1 - np.exp([self.base[rate, "cut", 8, 0, 5, cf, a] for a in (2,5)])
            self.loading[rate,bf,cf] = np.sum(features.conj()*load_at_nodes,axis=0) / (
                np.sum(abs(features)**2,axis=0) + 1e-16)

    def log_target(self, rate, bf, boost, width, cf, cut):
        if not (0 <= boost <= 10 and 0 <= width <= 10 and 0 <= cut <= 10):
            raise ValueError("Control outside [0, 10]")
        freq = self.grids[rate]
        nodes = [self.base[rate, "cut", 8, 0, 5, cf, a] for a in self.cut_amounts[1:]]
        cut_log = interpolate(self.cut_amounts, np.stack([np.zeros_like(nodes[0]), *nodes]), cut)
        if boost == 0:
            return cut_log
        lattice = self.resonators[rate,bf]
        _, center, q = np.exp(physical_controls(lattice,max(boost,2),width))
        unit_gain = np.exp(lattice[:,:,0]).mean(axis=1) / np.square([2,5,10])
        _, ref_center, ref_q = np.exp(physical_controls(lattice,7,3))
        s = (1j*freq/(bf*1000))[:,None]
        denominator = s*s + s*center/q + center**2
        sensitivity = (s*s + s*ref_center/ref_q + ref_center**2) / denominator
        impedance = self.loading[rate,bf,cf] * (-np.expm1(cut_log)) * sensitivity
        peak = 1 + unit_gain.mean()*boost**2*s / (denominator*(1+impedance))
        return cut_log + np.log(abs(peak)) + 1j*np.unwrap(np.angle(peak),axis=0)


def main():
    model = LoadedModel()
    results = []
    for dataset in ("pultec_hf_validation","pultec_hf_fractional","pultec_hf_loaded_holdout"):
        rows, archive = read_dataset(ROOT / dataset)
        with archive:
            for row in rows:
                rate, *settings = controls(row)
                freq = model.grids[rate]
                np.testing.assert_array_equal(freq, archive[f"frequency_{rate}"])
                band = (freq>=1000) & (freq<=18000)
                target = np.exp(model.log_target(rate,*settings))
                observed = archive[f"response_{row['index']:03d}"][band]
                regular = model.predict(rate,*settings)
                delayed = np.column_stack([make_taps(freq,h,rate,8) for h in target.T])
                for label, taps, delay in (("direct", regular, 0), ("delay8", delayed, 8)):
                    if row["group"] == "neutral":
                        expected = np.zeros_like(taps)
                        expected[delay] = 1
                        np.testing.assert_array_equal(taps, expected)
                    h = model.basis(freq[band],rate) @ taps
                    h *= np.exp(2j*np.pi*freq[band]*delay/rate)[:,None]
                    results.append(dict(dataset=dataset, method=label, settings=controls(row),
                                        group=row["group"], mapping=metric(target[band],observed),
                                        peak=float(max(abs(np.fft.rfft(taps,8192,axis=0)).flat)),
                                        **metric(h,observed)))
    (ROOT / "pultec_hf/model-loaded-report.json").write_text(
        json.dumps(results,indent=2,allow_nan=False)+"\n", encoding="utf-8")
    for dataset in sorted({r["dataset"] for r in results}):
        for label in ("direct","delay8"):
            sub = [r for r in results if r["dataset"]==dataset and r["method"]==label and r["group"].startswith("joint")]
            print(dataset,label,len(sub),max(r["mapping"]["db"] for r in sub),
                  max(r["db"] for r in sub),max(r["deg"] for r in sub))


if __name__ == "__main__":
    main()
