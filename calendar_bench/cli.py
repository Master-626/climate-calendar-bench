"""Local CLI. Stable exit code 2 for input, replay and integrity failures."""

import argparse
import json
import sys
from pathlib import Path
from . import __version__


def parser():
    p = argparse.ArgumentParser(prog="calendar-bench", description="Compare daily CF calendar mappings and keep the evidence.")
    p.add_argument("--version", action="version", version=__version__)
    subs = p.add_subparsers(dest="command", required=True)
    for name, help_ in [
        ("sample","Write a synthetic two-year CF NetCDF"), ("inspect","Read the CF axis and eligible variables"),
        ("run","Apply both strategies to the same source"), ("replay","Rebuild and match frozen evidence"),
        ("verify","Check every artifact hash in a bundle"),
        ("summary","Summarize verified mapping counts by variable"),
        ("studio","Open a local review service")
    ]:
        s=subs.add_parser(name, help=help_)
        if name == "sample":
            s.add_argument("--calendar",required=True,choices=["360_day","noleap","proleptic_gregorian"])
        if name in ("sample","run","replay"):
            s.add_argument("--out",type=Path,required=True)
        if name in ("run","inspect","replay"):
            s.add_argument("--input",type=Path,required=True)
        if name == "run":
            s.add_argument("--config",type=Path,required=True)
        if name == "replay":
            s.add_argument("--frozen",type=Path,required=True)
        if name in ("verify", "summary"):
            s.add_argument("bundle",type=Path)
        if name == "summary":
            s.add_argument("--year",type=int,help="Count one year, including source-only dropped dates")
        if name == "studio":
            s.add_argument("--port",type=int,default=8765,help="Loopback port (0: choose free port)")
    return p


def main(argv=None):
    a=parser().parse_args(argv)
    try:
        from .audit import read_json, replay, run_audit, summarize, verify
        if a.command == "sample":
            from .samples import make_sample
            if a.out.exists() or a.out.is_symlink():
                raise ValueError("Sample path exists. Choose a new filename.")
            a.out.parent.mkdir(parents=True,exist_ok=True)
            make_sample(a.calendar,a.out)
            result={"sample":str(a.out),"calendar":a.calendar}
        elif a.command == "inspect":
            from .engine import inspect_input
            result=inspect_input(a.input)
        elif a.command == "run":
            result=run_audit(a.input,read_json(a.config),a.out)
        elif a.command == "replay":
            replay(a.input,a.frozen,a.out)
            result={"replayed":str(a.out),"byte_match":True}
        elif a.command == "verify":
            result=verify(a.bundle)
        elif a.command == "summary":
            result=summarize(a.bundle,a.year)
        else:
            from .web import serve
            if not 0 <= a.port <= 65535:
                raise ValueError("Port out of range.")
            serve(host="127.0.0.1",port=a.port)
            return 0
        print(json.dumps(result,indent=2,ensure_ascii=True))
        return 0
    except KeyboardInterrupt:
        return 130
    except (ValueError, TypeError, OSError, RuntimeError, KeyError, OverflowError) as e:
        print(f"calendar-bench: {e}",file=sys.stderr)
        return 2
