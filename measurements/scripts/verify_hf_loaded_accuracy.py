"""Score the fixed delay-8 HF model over every distinct measured setting."""

from collections import defaultdict
import json

import numpy as np

from model_hf_loaded import LoadedModel
from model_pultec_hf_fir import ROOT, controls, read_dataset
from probe_hf_delayed_fir import make_taps
from probe_hf_loaded_resonator import metric


DATASETS = (
    "pultec_hf",
    "pultec_hf_exact_axes",
    "pultec_hf_cut_calibration",
    "pultec_hf_interaction",
    "pultec_hf_validation",
    "pultec_hf_fractional",
    "pultec_hf_cut_holdout",
    "pultec_hf_loaded_holdout",
)


def role(dataset, group):
    if group == "neutral":
        return "neutral"
    if (dataset == "pultec_hf" and group in ("boost", "cut")
            or dataset == "pultec_hf_cut_calibration" and group == "cut"
            or dataset == "pultec_hf_interaction" and group == "joint_train"):
        return "train"
    if dataset == "pultec_hf_exact_axes" and group == "boost":
        return "interaction_axis"
    return "holdout"


def main():
    model = LoadedModel()
    bases = {}
    for rate, freq in model.grids.items():
        band = (freq >= 1000) & (freq <= 18000)
        basis = model.basis(freq[band], rate)
        bases[rate] = band, basis * np.exp(2j * np.pi * freq[band] * 8 / rate)[:, None]
    samples = {}
    duplicates = []
    for dataset in DATASETS:
        rows, archive = read_dataset(ROOT / dataset)
        with archive:
            for rate, freq in model.grids.items():
                np.testing.assert_array_equal(freq, archive[f"frequency_{rate}"])
            for row in rows:
                setting = controls(row)
                rate, *params = setting
                group = row["group"]
                source = dict(dataset=dataset, group=group, index=row["index"],
                              role=role(dataset, group), sha256=row["sha256"])
                band, basis = bases[rate]
                if setting in samples:
                    stored = samples[setting]
                    entry = dict(setting=setting, reference=stored["sources"][0],
                                 duplicate=source, same_wav=source["sha256"] in {
                                     r["sha256"] for r in stored["sources"]})
                    duplicates.append(entry)
                    stored["sources"].append(source)
                    if entry["same_wav"]:
                        continue
                else:
                    freq = model.grids[rate]
                    target = np.exp(model.log_target(rate, *params))
                    taps = np.column_stack([make_taps(freq, curve, rate, 8) for curve in target.T])
                    samples[setting] = stored = dict(setting=setting, sources=[source],
                                                    realized=basis @ taps, target=target[band],
                                                    worst=[])
                observed = archive[f"response_{row['index']:03d}"][band]
                stored["worst"].append(dict(source=source, **metric(stored["realized"], observed),
                                            target=metric(stored["target"], observed)))

    reports = []
    groups = defaultdict(list)
    for sample in samples.values():
        roles = {s["role"] for s in sample["sources"]}
        assigned = next(r for r in ("neutral", "train", "interaction_axis", "holdout") if r in roles)
        label = sample["sources"][0]["group"]
        control = label if label in ("neutral", "boost", "cut") else "joint"
        record = dict(setting=sample["setting"], role=assigned, control=control,
                      sources=sample["sources"], references=sample["worst"],
                      db=max(r["db"] for r in sample["worst"]),
                      deg=max(r["deg"] for r in sample["worst"]))
        record["passed"] = record["db"] <= 0.1 and record["deg"] <= 2
        reports.append(record)
        groups[assigned, control].append(record)
    summaries = []
    for (assigned, control), group in sorted(groups.items()):
        max_db = max(group, key=lambda r: r["db"])
        max_deg = max(group, key=lambda r: r["deg"])
        summary = dict(role=assigned, control=control, count=len(group),
                       passed=sum(r["passed"] for r in group),
                       max_db=max_db["db"], db_setting=max_db["setting"],
                       max_deg=max_deg["deg"], deg_setting=max_deg["setting"])
        summaries.append(summary)
        print(summary)
    print(len(reports), "unique settings;", len(duplicates), "duplicate rows;",
          sum(not r["same_wav"] for r in duplicates), "non-identical duplicates")
    output = ROOT / "pultec_hf" / "loaded-accuracy.json"
    output.write_text(json.dumps(dict(delay=8, band_hz=[1000, 18000], summaries=summaries,
                                      duplicates=duplicates, rows=reports), indent=2,
                                 allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
