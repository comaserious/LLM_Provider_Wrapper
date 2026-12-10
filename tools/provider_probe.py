"""Developer CLI; replay by default, no automatic dotenv loading."""

import argparse
import asyncio
from pathlib import Path

from tests.helpers.probe import run_probe
from tests.helpers.profiles import load_profile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true")
    mode.add_argument("--local", action="store_true")
    parser.add_argument("--capture-dir", type=Path)
    parser.add_argument("--scenario", action="append")
    args = parser.parse_args()
    profile = load_profile(args.profile)
    selected = "live" if args.live else "local" if args.local else "replay"
    if args.capture_dir and selected == "replay":
        parser.error("capture requires explicit --live or --local")
    report = asyncio.run(
        run_probe(
            profile, args.scenario or profile.scenarios, mode=selected, capture_dir=args.capture_dir
        )
    )
    print(report.model_dump_json(indent=2))
    statuses = [x.status for x in report.results.values()]
    return 1 if "failed" in statuses else 2 if "not_run" in statuses else 0


if __name__ == "__main__":
    raise SystemExit(main())
