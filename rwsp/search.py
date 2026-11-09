"""Human-language frontend for the registered bounded weight-editing study."""
import argparse
from pathlib import Path
import sys


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command',required=True)
    for command in ('search','smoke'):
        sub = commands.add_parser(command)
        sub.add_argument('--protocol',type=Path,required=True)
        sub.add_argument('--output',type=Path,required=True)
        if command == 'search':
            sub.add_argument('--request',required=True,help='Your goal in ordinary language; the supplied protocol fixes the task and budget.')
    args = parser.parse_args(argv)
    try:
        if args.command == 'search':
            if not args.request.strip() or len(args.request)>4096:
                raise ValueError('Describe your request in 1–4096 characters.')
            print('Your request is recorded. This command supports only the registered arithmetic-comparison task; other goals are unsupported. Running within its frozen budget.',flush=True)
            from .search_controller import run
            report = run(args.protocol,args.output,args.request)
        else:
            print('Starting one registered operational training check. No final scoring is permitted.',flush=True)
            from .search_smoke import run_smoke
            report = run_smoke(args.protocol,args.output)
    except (OSError,ValueError,RuntimeError,KeyError,TypeError) as error:
        print(f'The registered operation stopped: {error}',file=sys.stderr)
        return 1
    print(report.get('human_message',f"Operational check {report.get('status','complete')}."),flush=True)
    print(f"Evidence saved in {args.output}/report.json",flush=True)
    return 0 if report.get('scientific_pass',report.get('status')=='ok') else 1


if __name__=='__main__':
    raise SystemExit(main())
