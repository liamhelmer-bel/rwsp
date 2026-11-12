"""Human interface for offline Phase 4 preparation and reviewable plans."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from .targets import strict_json, read_regular
from .training_smoke import prepare, run, ROOT, PROTOCOL, digest
from .run_spec import validate_run_spec, estimate, approval_report, template_spec


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['prepare', 'validate', 'estimate', 'plan', 'run', 'ingest'])
    parser.add_argument('--spec', type=Path)
    parser.add_argument('--output', type=Path, default=ROOT / 'runs/phase4-surgeon-smoke-v1')
    parser.add_argument('--json', action='store_true', help='emit strict machine-readable JSON')
    args = parser.parse_args(argv)
    try:
        if args.command == 'prepare':
            prepare()
            result = {'status': 'ok', 'message': 'Synthetic split bytes match their frozen manifests. Runtime reads reward only.'}
        elif args.command == 'run':
            result = run(args.output)
        elif args.command == 'ingest':
            from .ingest import draft_ontology
            recorded = datetime.now(timezone.utc).date().isoformat()
            result = draft_ontology(args.output, ROOT, experiment_id='exp-surgeon-training-smoke-v1',
                                    run_id=recorded.replace('-', '') + '-surgeon-training-smoke-v1',
                                    recorded=recorded, protocol_path=str(PROTOCOL))
        else:
            import subprocess
            spec = strict_json(read_regular(args.spec, 65536)) if args.spec else template_spec(
                subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                digest(read_regular(ROOT / PROTOCOL, 65536)))
            validated = validate_run_spec(spec)
            result = {'status': 'ok', 'spec': validated} if args.command == 'validate' else estimate(validated) if args.command == 'estimate' else approval_report(validated)
    except (OSError, ValueError) as error:
        parser.exit(1, f'Phase 4 stopped: {error}\n')
    if args.json:
        print(json.dumps(result, sort_keys=True, indent=2, allow_nan=False))
    else:
        if args.command == 'plan':
            print('Remote launch is blocked. Required inputs:')
            for missing in result['missing']:
                print(f'  - {missing}')
            print('Missing prices remain unknown; a process timeout does not bound provider billing.')
        elif args.command == 'estimate':
            print(f'Requested device time: {result["requested_device_hours"]:.6f} hours')
            print(f'Conditional compute cost (USD): {result["conditional_compute_usd"]}')
            print('Storage, transfer, tax and billing after process exit remain outside this estimate.')
        elif args.command == 'ingest':
            print(json.dumps(result, sort_keys=True, indent=2, allow_nan=False))
            print('Draft only. Authoritative ontology was not changed.')
        else:
            print(result.get('message', f'Phase 4 {args.command}: {result.get("status", "prepared")}'))
    return 0 if result.get('status', 'ok') == 'ok' else 1


if __name__ == '__main__':
    raise SystemExit(main())
