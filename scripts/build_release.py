"""Rebuild three release kits from a reviewed literal member list, without Git or network."""
import argparse
import base64
import csv
import io
import hashlib
import os
from pathlib import Path, PurePosixPath
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
VERSION = "0.1.0"
SOURCE = f"climate-calendar-bench-{VERSION}"
WHEEL = f"climate_calendar_bench-{VERSION}-py3-none-any.whl"
TEXT = {".md",".css",".js",".json",".toml",".txt",".csv",".html",".py",".yml",".yaml",".vtt",".svg"}
OTHER_TEXT = {"LICENSE",".gitattributes",".gitignore",".nojekyll"}
BINARY = {".png",".jpg",".webp",".mp4",".nc",".webm",".ico"}
def blob(path):
    data=path.read_bytes()
    return data.replace(b"\r\n",b"\n") if path.suffix in TEXT or path.name in OTHER_TEXT else data

def members():
    lines=(ROOT/"release-files.txt").read_text(encoding="utf-8").splitlines()
    if sorted(set(lines)) != lines or "release-files.txt" not in lines:
        raise ValueError("Invalid or unsorted release-files.txt")
    for n in lines:
        p=PurePosixPath(n)
        if p.is_absolute() or ".." in p.parts or "\\" in n or ":" in n or p.as_posix()!=n:
            raise ValueError("Unsafe release path")
        item=ROOT/n
        if item.is_symlink() or not item.is_file() or not item.resolve().is_relative_to(ROOT):
            raise ValueError(f"Missing or linked release member: {n}")
        if p.suffix not in TEXT | BINARY and p.name not in OTHER_TEXT:
            raise ValueError(f"Unreviewed release type: {n}")
    return lines

def archive(path, entries):
    with zipfile.ZipFile(path,"x",compression=zipfile.ZIP_STORED) as z:
        for n,b in sorted(entries):
            item=zipfile.ZipInfo(n,date_time=(2020,1,1,0,0,0))
            item.create_system=3
            item.external_attr=0o100644 << 16
            z.writestr(item,b)
    with zipfile.ZipFile(path) as z:
        if z.testzip(): raise ValueError("Archive CRC failure")

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out",required=True,type=Path,help="New directory")
    dest=ap.parse_args().out.absolute()
    if dest.exists(): raise SystemExit("Refusing to overwrite existing release directory")
    dest.parent.mkdir(parents=True,exist_ok=True)
    names=members()
    with tempfile.TemporaryDirectory(dir=dest.parent,prefix=".release-") as t:
        scratch=Path(t); src=scratch/"clean"; built=scratch/"built"; stage=scratch/"dist"
        stage.mkdir(); built.mkdir()
        for n in names:
            to=src/n; to.parent.mkdir(parents=True,exist_ok=True); to.write_bytes(blob(ROOT/n))
        # Build backend sees only reviewed files and no local absolute-path metadata.
        subprocess.run([sys.executable,"-m","build","--wheel","--no-isolation","--outdir",str(built)],
                       cwd=src,check=True,env={**os.environ,"SOURCE_DATE_EPOCH":"1577836800","PYTHONHASHSEED":"0"})
        with zipfile.ZipFile(built/WHEEL) as wheel:
            # Make text and the generated RECORD independent of backend directory
            # enumeration order and the build host's newline conventions.
            data={n:wheel.read(n).replace(b"\r\n",b"\n") for n in wheel.namelist()
                  if not n.endswith(".dist-info/RECORD")}
            record=next(n for n in wheel.namelist() if n.endswith(".dist-info/RECORD"))
            stream=io.StringIO(newline="")
            writer=csv.writer(stream,lineterminator="\n")
            for n,b in sorted(data.items()):
                encoded=base64.urlsafe_b64encode(hashlib.sha256(b).digest()).rstrip(b"=").decode("ascii")
                writer.writerow([n,"sha256="+encoded,len(b)])
            writer.writerow([record,"",""])
            data[record]=stream.getvalue().encode("utf-8")
            archive(stage/WHEEL, list(data.items()))
        archive(stage/f"{SOURCE}-source.zip", [(f"{SOURCE}/{n}",blob(ROOT/n)) for n in names])
        sample=[(n,blob(ROOT/n)) for n in names if n.startswith("examples/")]
        archive(stage/f"{SOURCE}-evidence.zip", sample + [("LICENSE",blob(ROOT/"LICENSE")),("README.md",blob(ROOT/"examples"/"README.md"))])
        sums="".join(hashlib.sha256(p.read_bytes()).hexdigest()+"  "+p.name+"\n" for p in sorted(stage.iterdir()))
        (stage/"SHA256SUMS.txt").write_text(sums,encoding="ascii",newline="\n")
        stage.rename(dest)
    print(sums,end="")
if __name__=="__main__":
    main()
