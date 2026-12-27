"""Build a Windows x64 installer from a prepared AltaiR EQ LF VST3 bundle."""

import argparse
import hashlib
import os
from pathlib import Path
import re
import subprocess


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("bundle", type=Path)
parser.add_argument("output_directory", type=Path)
args = parser.parse_args()

payload = (
    "Contents/x86_64-win/AltaiR EQ LF.vst3",
    "Contents/Resources/moduleinfo.json",
)
presets = Path(__file__).resolve().parents[2] / "presets" / "reaper"
sources = {name: args.bundle / name for name in payload}
for name in ("Neutral", "Soft Bass 60 Hz", "Boost and Attenuation 60 Hz"):
    file = name + ".RfxChain"
    sources["Contents/Resources/Presets/" + file] = presets / file
metadata = (args.bundle / payload[1]).read_text(encoding="utf-8")
version = re.search(r'"Version"\s*:\s*"(\d+\.\d+\.\d+)"', metadata)
if version is None:
    parser.error("Could not read the VST3 version")

args.output_directory.mkdir(parents=True, exist_ok=True)
output = args.output_directory / f"AltaiR-EQ-LF-{version[1]}-Setup-x64.exe"
compiler = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
subprocess.run(
    [str(compiler), "/nologo", "/platform:x64", "/r:System.Windows.Forms.dll",
     f"/out:{output}", str(Path(__file__).with_name("Setup.cs"))]
    + [f"/resource:{path},{name}" for name, path in sources.items()],
    check=True,
)
reported = subprocess.check_output([str(output.resolve()), "--verify"], text=True)
expected = [
    hashlib.sha256(path.read_bytes()).hexdigest().upper() + " " + name
    for name, path in sources.items()
]
if reported.splitlines() != expected:
    raise RuntimeError("Installer resource hashes differ from the source bundle")
print(output.resolve())
