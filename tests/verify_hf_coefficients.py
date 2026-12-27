"""Verify C++ coefficient generation against the auditioned Python model."""
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys


def main():
    root = Path(__file__).resolve().parents[1]
    bank = root / "dsp/data/hf-v1.bin"
    fixtures = json.loads((root / "measurements/results/pultec_hf/hf-bank-fixtures.json").read_text())
    if hashlib.sha256(bank.read_bytes()).hexdigest() != fixtures["bank_sha256"]:
        raise ValueError("Different HF model bank")
    worst = 0
    for case in fixtures["cases"]:
        command = [sys.argv[1], str(bank), *map(str,case["controls"])]
        output = subprocess.check_output(command, text=True)
        values = [float(x) for x in output.split()]
        expected = [x for pair in case["taps"] for x in pair]
        if len(expected) != 256 or len(values) != 256 or not all(map(math.isfinite, values)):
            raise ValueError(f"Invalid taps: {case['controls']}")
        worst = max(worst, max(abs(x-y) for x,y in zip(values,expected)))
    if worst > 1e-9:
        raise ValueError(f"C++/Python FIR error: {worst}")
    print("Checked",len(fixtures["cases"]),"stereo kernels; maximum coefficient error",worst)


if __name__ == "__main__":
    main()
