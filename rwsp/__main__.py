"""Run with uv run python -m rwsp."""

import argparse
import json
from pathlib import Path

from .splits import build_manifest, verify_manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Freeze or verify disjoint evaluation splits")
    parser.add_argument("command", choices=("freeze-splits", "verify-splits"))
    parser.add_argument("--reward", type=Path, required=True)
    parser.add_argument("--held-out", type=Path, required=True)
    parser.add_argument("--final", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    args = parser.parse_args()
    paths = {"reward": args.reward, "held_out": args.held_out, "final": args.final}
    try:
        if args.command == "verify-splits":
            verify_manifest(json.loads(args.manifest.read_text(encoding="utf-8")), paths)
            print("Split manifest verified")
        else:
            encoded = json.dumps(build_manifest(paths), sort_keys=True, indent=2) + "\n"
            with args.manifest.open("x", encoding="utf-8") as output:
                output.write(encoded)
            print(f"Split manifest written: {args.manifest}")
    except (OSError, ValueError) as error:
        parser.exit(1, f"rwsp: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
