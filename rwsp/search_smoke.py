"""Single frozen CPU or ROCm operational LoRA smoke; no comparison scoring."""
from pathlib import Path
import time

from .search_ledger import Caps, Ledger
from .search_protocol import ROOT, init_request, prepare
from .search_worker import Resident
from .search_state import write_report


def run_smoke(protocol_path: Path, output: Path) -> dict:
    if output.exists():
        raise FileExistsError('output exists; use a new output directory')
    process_started = time.process_time()
    initial_started = time.monotonic()
    prepared = False
    try:
        protocol, params, _, started = prepare(protocol_path, output)
        prepared = True
        return _prepared_smoke(protocol, params, started, output, initial_started, process_started)
    except Exception as error:
        return write_report(output, {'status':'error','stage':'initialization_or_reporting' if prepared else 'preflight','error_type':type(error).__name__,
            'error':str(error),'total_seconds':time.monotonic()-initial_started,
            'preflight_process_cpu_seconds':time.process_time()-process_started,
            'accounting_complete':False,'attempt_latch_status':'unknown; inspect protocol latch before any successor',
            'final_consumed':False})


def _prepared_smoke(protocol, params, started, output, initial_started, process_started):
    if protocol['kind'] != 'phase3_lora_smoke' or protocol['steps'] != 1 or protocol['reward_groups'] != 2:
        raise ValueError('not an approved one-step operational smoke')
    device = protocol['device']
    python = ROOT/params['rocm_python' if device == 'cuda' else 'cpu_python']
    worker = None
    ledger = Ledger(output/'costs.jsonl',params['host_logical_cpus'],
                    Caps(protocol['total_wall_seconds'],protocol['max_cpu_seconds'],protocol['total_wall_seconds']))
    ledger.started = initial_started
    ledger.charge('trusted_preflight',time.monotonic()-initial_started,time.process_time()-process_started)
    stage_started = time.monotonic()
    try:
        worker = Resident(python)
        remaining = protocol['total_wall_seconds']-(time.monotonic()-started)-2
        if remaining <= 0:
            raise ValueError('no remaining smoke budget before load')
        result, elapsed, cpu = worker.call(init_request(params,device),seconds=remaining,
                                           cpu_seconds=ledger.remaining()['cpu_seconds'])
        runtime_pin = result.get('runtime')
        ledger.charge('model_load',elapsed,cpu,gpu=device=='cuda')
        stage_started = time.monotonic()
        remaining = protocol['total_wall_seconds']-(time.monotonic()-started)-2
        if remaining <= 0:
            raise ValueError('no remaining smoke budget before training')
        result, elapsed, cpu = worker.call({'action':'smoke','reward_path':str(ROOT/params['data_directory']/'reward.jsonl'),
                  'output_dir':str(output/'adapter'),'max_seconds':remaining,
                  'max_cpu_seconds':ledger.remaining()['cpu_seconds']-4}, seconds=remaining,
                  cpu_seconds=ledger.remaining()['cpu_seconds']-4)
        ledger.charge('one_step_save_restore',elapsed,cpu,gpu=device=='cuda')
        stage_started = time.monotonic()
        worker.close()
        cleanup_elapsed = time.monotonic()-stage_started
        ledger.charge('worker_cleanup',cleanup_elapsed,params['host_logical_cpus']*cleanup_elapsed,
                      gpu=device=='cuda',cpu_accounting='whole-host conservative cleanup upper bound')
        elapsed_total = time.monotonic()-initial_started
        if elapsed_total > protocol['total_wall_seconds']:
            raise ValueError('total smoke budget exceeded')
        report = {**result,'status':'ok','device':device,'total_seconds':elapsed_total,
                  'runtime':runtime_pin,'parameters_sha256':protocol['parameters_sha256'],
                  'scope':'Operational one-step feasibility only; no quality comparison or hyperparameter tuning.'}
    except Exception as error:
        failure_elapsed = max(time.monotonic()-stage_started,getattr(error,'elapsed_seconds',0.))
        cpu = getattr(error,'conservative_cpu_seconds',None)
        if cpu is None:
            cpu = params['host_logical_cpus']*failure_elapsed
        ledger.charge('failed_stage',failure_elapsed,cpu,gpu=device=='cuda',status='failed',quiescent=device!='cuda')
        report = {'status':'error','error_type':type(error).__name__,'error':str(error),
                  'total_seconds':time.monotonic()-started,'device':device}
    finally:
        if worker is not None and not worker.closed:
            cleanup_started = time.monotonic()
            try:
                worker.close()
            except Exception as error:
                ledger.unknown = True
                report.update(status='error',cleanup_error=str(error))
            finally:
                cleanup_elapsed = time.monotonic()-cleanup_started
                ledger.charge('failed_worker_cleanup',cleanup_elapsed,params['host_logical_cpus']*cleanup_elapsed,
                              gpu=device=='cuda',quiescent=device!='cuda')
        ledger.close()
    if report['status']=='ok' and not ledger.valid():
        report.update(status='error',error='full smoke resource cap/accounting failed')
    report['total_seconds'] = time.monotonic()-initial_started
    report['costs'] = ledger.totals
    return write_report(output,report)
