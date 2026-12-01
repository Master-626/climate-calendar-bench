"""Release CI: clean offline wheel build twice, reproducibility and installed CLI checks."""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def cmd(*args, cwd=ROOT, env=None):
    subprocess.run([str(x) for x in args],cwd=cwd,env=env,check=True)
def main():
    p=argparse.ArgumentParser(description=__doc__);p.parse_args()
    with tempfile.TemporaryDirectory() as td:
        t=Path(td)
        for name in ("a","b"):
            cmd(sys.executable,"scripts/build_release.py","--out",t/name)
        first={x.name:sha(x) for x in (t/"a").iterdir()}
        assert first=={x.name:sha(x) for x in (t/"b").iterdir()}, "Release bytes differ between builds"
        wheel=next((t/"a").glob("*.whl"))
        with zipfile.ZipFile(wheel) as z:
            assert {"calendar_bench/static/index.html","calendar_bench/static/studio.js","calendar_bench/static/studio.css"} <= set(z.namelist())
        # A temporary install directory comes first on sys.path; CWD is outside the repository.
        cmd(sys.executable,"-m","pip","install","--disable-pip-version-check","--no-deps","--no-compile","--target",t/"installed",wheel,cwd=t)
        env={**os.environ,"PYTHONPATH":str(t/"installed")}
        cmd(sys.executable,"-c","import calendar_bench,sys;from pathlib import Path;assert Path(calendar_bench.__file__).resolve().is_relative_to(Path(sys.argv[1]).resolve())",t/"installed",cwd=t,env=env)
        def cli(*a): cmd(sys.executable,"-m","calendar_bench",*a,cwd=t,env=env)
        cli("verify",ROOT/"examples/reference")
        cli("replay","--input",ROOT/"examples/360_day.nc","--frozen",ROOT/"examples/reference/frozen.json","--out",t/"replayed")
        cfg=ROOT/"examples/config.json"
        for cal in ("360_day","noleap","proleptic_gregorian"):
            sample=t/(cal+".nc")
            cli("sample","--calendar",cal,"--out",sample)
            assert sha(sample)==sha(ROOT/"examples"/sample.name),"Published synthetic input not reproducible"
            cli("run","--input",sample,"--config",cfg,"--out",t/("result-"+cal))
            cli("verify",t/("result-"+cal))
        print("Two release builds matched. Installed wheel runs independently. All three synthetic originals match.")
if __name__=="__main__":
    main()
