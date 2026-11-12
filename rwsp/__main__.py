"""Run with uv run python -m rwsp."""

import argparse
import json
from pathlib import Path

from .doctor import doctor
from .splits import build_manifest, verify_manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="RWSP trusted preparation and operational preflight")
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("freeze-splits", "verify-splits"):
        split = commands.add_parser(command)
        split.add_argument("--reward", type=Path, required=True)
        split.add_argument("--held-out", type=Path, required=True)
        split.add_argument("--final", type=Path, required=True)
        split.add_argument("--manifest", type=Path, required=True)
    phase4 = commands.add_parser('phase4', help='Phase 4 offline preparation, plans and draft evidence')
    phase4.add_argument('arguments', nargs=argparse.REMAINDER)
    preflight = commands.add_parser("doctor", help="read-only local resources and endpoint check")
    preflight.add_argument("--base-url", default="http://127.0.0.1:8000/v1")
    preflight.add_argument("--timeout", type=float, default=10.0)
    preflight.add_argument("--smoke", action="store_true", help="request one unscored 16-token completion")
    preflight.add_argument("--model")
    preflight.add_argument("--disk-path", type=Path, default=Path.cwd())
    args = parser.parse_args()
    if args.command == 'phase4':
        from .phase4 import main as phase4_main
        return phase4_main(args.arguments)
    if args.command == "doctor":
        try:
            report = doctor(args.base_url, args.timeout, args.smoke, args.model, args.disk_path)
        except ValueError as error:
            parser.exit(2, f"rwsp: {error}\n")
        print(json.dumps(report, sort_keys=True, indent=2))
        return 0 if report["status"] == "ok" else 1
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
