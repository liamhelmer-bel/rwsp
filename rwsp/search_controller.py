"""Bounded registered task orchestration; final data cannot guide adaptation."""
import os
from pathlib import Path
import time

from .search_data import load_split
from .search_ledger import BudgetExhausted, Caps, Ledger
from .search_messages import editor_prompt, matched_random, validate_message, validate_recipe
from .search_protocol import ROOT, init_request, prepare, verify_editor_pin
from .search_state import Selection, consume_final, write_report
from .search_commit import commit_selection
from .search_stats import ARMS, group_scores, summarize_final
from .search_worker import Resident, WorkerFailure
from .targets import canonical_json, strict_json

BASE = {'kind': 'base'}


class StudyGateFailure(RuntimeError):
    """An observed ordinary gate failure, without an infrastructure allegation."""


class Study:
    def __init__(self, protocol, params, manifest, output, started, worker_factory=Resident,
                 selection_commit=commit_selection):
        self.protocol, self.params, self.manifest = protocol, params, manifest
        self.output, self.started, self.factory = output, started, worker_factory
        self.workers, self.ledgers = [], {}
        self.selection = Selection(output)
        self.selection_commit = selection_commit
        self.directory = ROOT/params['data_directory']
        self.reward = load_split(self.directory, 'reward')
        self.cpu = self.gpu = self.endpoint = None
        self.shapes = {item['name']: tuple(item['shape']) for item in init_request(params, 'cpu')['target_spec']['target']['tensors']}
        self.control_status = {}
        self.raw = (output/'raw-stages.jsonl').open('xb')

    def ledger(self, arm, caps=Caps()):
        ledger = Ledger(self.output/f'{arm}-costs.jsonl', self.params['host_logical_cpus'], caps)
        self.ledgers[arm] = ledger
        return ledger

    def remaining_total(self):
        return self.protocol['total_wall_seconds'] - (time.monotonic() - self.started)

    def launch(self, name, device, ledger):
        python = ROOT/self.params['rocm_python' if device == 'cuda' else 'cpu_python']
        worker = self.factory(python)
        self.workers.append(worker)
        self.call(ledger, worker, init_request(self.params, device), stage=f'{name}_load', cap=90,gpu=device=='cuda')
        self.call(ledger, worker, {'action': 'warmup', 'reward_path': str(self.directory/'reward.jsonl')},
                  stage=f'{name}_no_update_warmup', cap=90,gpu=device=='cuda')
        return worker

    def call(self, ledger, worker, request, *, stage, gpu=False, endpoint=False, cap=90,
             reserve_wall=2, reserve_cpu=8):
        seconds = min(ledger.admit(gpu=gpu, endpoint=endpoint, stage_cap=cap,
                    reserve_wall=reserve_wall, reserve_cpu=reserve_cpu), self.remaining_total()-2)
        if seconds <= 0:
            raise BudgetExhausted('total study deadline')
        cpu_cap = max(.01, ledger.remaining()['cpu_seconds'] - reserve_cpu)
        request = {**request, 'max_cpu_seconds': cpu_cap}
        before = time.monotonic()
        try:
            result, elapsed, cpu = worker.call(request, seconds=seconds, cpu_seconds=cpu_cap, endpoint=endpoint)
        except (WorkerFailure, OSError, ValueError) as error:
            elapsed = time.monotonic()-before
            cpu = getattr(error, 'conservative_cpu_seconds', None)
            if cpu is None:
                cpu = elapsed*self.params['host_logical_cpus']
            ledger.charge(stage, getattr(error,'elapsed_seconds',elapsed), cpu, gpu=gpu,
                          endpoint=endpoint, status='failed', quiescent=not (gpu or endpoint), error=str(error),
                          failure_cpu_accounting='whole-host conservative bound including cleanup')
            raise
        ledger.charge(stage, elapsed, cpu, gpu=gpu, endpoint=endpoint,
                      status='rejected' if result.get('rejection') or result.get('rejected') else result['status'],
                      usage=result.get('usage'), quiescent=True)
        self.raw.write(canonical_json({'stage':stage,'result':result})+b'\n')
        self.raw.flush()
        os.fsync(self.raw.fileno())
        return result

    def score(self, ledger, candidate, rows, split='reward', template=0, bias=(0.,0.,0.)):
        result = self.call(ledger, self.cpu, {'action': 'score', 'candidate': candidate,
                           'rows': rows, 'template': template, 'bias': bias}, stage=f'{split}_probe')
        predictions = {row['id']: row['prediction'] for row in result['records']}
        groups = group_scores(rows, predictions, self.manifest['groups'][split])
        return groups, result

    def add(self, arm, candidate, ledger, *, real=False, template=0, bias=(0.,0.,0.)):
        groups, result = self.score(ledger, candidate, self.reward, template=template, bias=bias)
        candidate = {**candidate, '_template': template, '_bias': list(bias)}
        self.selection.add(arm, candidate, sum(groups.values()), ledger.cpu + ledger.gpu, real_edit=real)
        return sum(groups.values()), result

    def compiled(self, ledger, recipe, name):
        result = self.call(ledger, self.cpu, {'action': 'compile', 'recipe': recipe,
                           'output_dir': str(self.output/name)}, stage='compile_validate_register')
        if result.get('rejected'):
            return None
        return result['candidate']

    def adapt_decoding(self, base_count):
        ledger = self.ledger('decoding')
        self.selection.add('decoding', {**BASE, '_template':0, '_bias':[0,0,0]}, base_count, 0)
        for template in (0, 1):
            _, result = self.score(ledger, BASE, self.reward, template=template)
            records = {row['id']: row['logits'] for row in result['records']}
            for bias in self.params['decoding_bias_grid']:
                labels = {key: 'ABC'[max(range(3), key=lambda i: (values[i]+bias[i], -i))]
                          for key, values in records.items()}
                groups = group_scores(self.reward, labels, self.manifest['groups']['reward'])
                self.selection.add('decoding', {**BASE, '_template':template, '_bias':bias}, sum(groups.values()), ledger.cpu)

    def adapt_editor(self, base_count):
        ledger = self.ledger('editor')
        self.selection.add('editor', {**BASE, '_template':0, '_bias':[0,0,0]}, base_count, 0)
        feedback, recipes = [], []
        endpoint = self.endpoint
        for attempt in range(3):
            prompt = editor_prompt([{k: row[k] for k in ('input','answer')} for row in self.reward], self.shapes, feedback)
            try:
                deadline = ledger.admit(gpu=True, endpoint=True, stage_cap=30, reserve_wall=8, reserve_cpu=120)
            except BudgetExhausted:
                break
            result = self.call(ledger, endpoint, {'base_url': self.params['editor_base_url'],
                'model': self.params['editor_model'], 'prompt': prompt, 'timeout': deadline},
                stage='editor_generation', gpu=True, endpoint=True, cap=deadline, reserve_wall=8, reserve_cpu=120)
            message = {'kind':'edit.v1','representation':'scale_columns.v1','target_sha256':self.params['target_sha256'],
                       'artifact_refs':[], 'payload':result.get('recipe'), 'budget':ledger.remaining()}
            try:
                validate_message(message, self.params['target_sha256'])
                recipe = validate_recipe(message['payload'], self.shapes)
            except ValueError as error:
                ledger.charge('editor_recipe_schema_rejected',0,0,status='rejected',reason=str(error)[:120])
                feedback.append({'attempt':attempt,'rejected':str(error)[:120]})
                continue
            candidate = self.compiled(ledger, recipe, f'editor-{attempt}')
            if candidate is None:
                feedback.append({'attempt':attempt,'rejected':'compiler validation rejected candidate'})
                continue
            count, _ = self.add('editor', candidate, ledger, real=True)
            recipes.append(recipe)
            feedback.append({'attempt':attempt,'reward_groups_correct':count,'groups':16})
        return recipes

    def adapt_random(self, recipes, base_count):
        ledger = self.ledger('random')
        self.selection.add('random', {**BASE, '_template':0, '_bias':[0,0,0]}, base_count, 0)
        if not recipes:
            self.control_status['random'] = 'missing_no_valid_editor_recipe'
            raise StudyGateFailure('no valid editor recipe; matched random unavailable')
        valid = 0
        for index, recipe in enumerate(recipes):
            candidate = self.compiled(ledger, matched_random(recipe, self.shapes, index), f'random-{index}')
            if candidate is not None:
                self.add('random', candidate, ledger, real=True)
                valid += 1
        self.control_status['random'] = 'available' if valid else 'matched_random_all_rejected'
        if not valid:
            raise StudyGateFailure('matched_random_all_rejected; no comparable random candidate')

    def adapt_analytic(self, base_count):
        ledger = self.ledger('analytic')
        self.selection.add('analytic', {**BASE, '_template':0, '_bias':[0,0,0]}, base_count, 0)
        result = self.call(ledger, self.cpu, {'action':'telemetry','reward_path':str(self.directory/'reward.jsonl')},stage='reward_activations')
        for index, (count, factor) in enumerate(self.params['analytic_variants']):
            recipe = {'scale_columns':[{'tensor':name,'columns':columns[:count], 'factors':[factor]*count}
                                      for name, columns in result['columns'].items()]}
            candidate = self.compiled(ledger, recipe, f'analytic-{index}')
            if candidate is not None:
                self.add('analytic', candidate, ledger, real=True)

    def assert_idle(self, ledger):
        result = self.call(ledger, self.endpoint, {'action':'quiescence','base_url':self.params['editor_base_url'],
                           'timeout':2}, stage='server_idle_check', cap=3)
        if result.get('quiescent') is not True:
            ledger.unknown = True
            raise WorkerFailure('outside generation or unknown server quiescence', unknown_quiescence=True)

    def adapt_lora(self, base_count):
        ledger = self.ledger('lora')
        self.selection.add('lora', {**BASE, '_template':0, '_bias':[0,0,0]}, base_count, 0)
        # Optimizer construction/load was charged to common preparation before adaptive clocks.
        for target_step in self.params['lora_checkpoints']:
            self.assert_idle(ledger)
            try:
                seconds = ledger.admit(gpu=True, stage_cap=90, reserve_wall=8, reserve_cpu=120)
            except BudgetExhausted:
                break
            result = self.call(ledger, self.gpu, {'action':'train_until','target_step':target_step,
                'max_seconds':seconds}, stage=f'lora_train_to_{target_step}',gpu=True,cap=seconds,
                reserve_wall=8,reserve_cpu=120)
            if result['status'] == 'budget_exhausted':
                break
            self.add('lora', result['candidate'], ledger, real=True)

    def checks(self):
        path = self.selection.freeze()
        checks = self.ledger('trusted_checks', Caps(1200, 20000, 0))
        held_rows = load_split(self.directory, 'held_out')
        counts = {}
        for arm in ARMS:
            candidate = self.selection.candidates[arm]['candidate']
            groups, _ = self.selected_score(checks, candidate, held_rows, 'held_out')
            counts[arm] = sum(groups.values())
        flags = self.selection.held_out(counts['unchanged'], counts)
        provenance = strict_json((self.output/'provenance.json').read_bytes())
        committed = self.selection_commit({'selection':self.selection.candidates,'held_out':flags,
                         'data_manifest_sha256':self.params['data_manifest_sha256'],
                         'original_code_commit':provenance['code_commit']}, provenance['source_sha256'])
        consume_final(self.output, path, self.params['data_manifest_sha256'])
        final_rows = load_split(self.directory, 'final')
        scores, secondary = {}, {}
        for arm in ARMS:
            candidate = self.selection.candidates[arm]['candidate']
            groups, result = self.selected_score(checks, candidate, final_rows, 'final')
            scores[arm] = groups
            by_id = {row['id']:row['answer'] for row in final_rows}
            confusion = {truth+prediction:0 for truth in 'ABC' for prediction in 'ABC'}
            for row in result['records']:
                confusion[by_id[row['id']]+row['prediction']] += 1
            secondary[arm] = {'examples':len(final_rows),'correct_examples':sum(confusion[label+label] for label in 'ABC'),
                              'confusion':confusion,'ties':result['ties']}
        self.close_worker(self.endpoint, checks, 'endpoint_client_cleanup')
        self.close_worker(self.cpu, checks, 'cpu_cleanup')
        checks.close()
        accounted = self.remaining_total() > 0 and all(ledger.valid() for ledger in self.ledgers.values())
        bins = {key:info['bin'] for key,info in self.manifest['groups']['final'].items()}
        report = summarize_final(scores,bins,real_edit=self.selection.candidates['editor']['real_edit'],
                    held_out_passed=flags['editor']['accepted'],accounting_complete=accounted)
        return {**report,'selection_commit':committed,'original_code_commit':provenance['code_commit'],
                'control_status':self.control_status,
                'matched_random_overlap_policy':'Random columns may overlap editor columns; count and exact factors are matched.',
                'secondary':secondary,'resource_totals':{arm:ledger.totals for arm,ledger in self.ledgers.items()},
                'scope':'Quality under usable common caps from prepared services; no deployment-cost advantage claim.',
                'human_message':'The comparison passed its registered gate.' if report['scientific_pass'] else
                   'The comparison is negative or inconclusive. Human direction is required before Phase 4.'}

    def selected_score(self, ledger, candidate, rows, split):
        actual = {key:value for key,value in candidate.items() if not key.startswith('_')}
        return self.score(ledger,actual,rows,split,candidate['_template'],candidate['_bias'])

    def run_adaptation(self):
        prep = self.ledger('preparation', Caps(600, 12000, 600))
        verify_editor_pin(self.params)
        self.cpu = self.launch('cpu', 'cpu', prep)
        base_groups, _ = self.score(prep, BASE, self.reward)
        base_count = sum(base_groups.values())
        if not 5 <= base_count <= 12:
            return {'status':'task_uninformative','reward_groups_correct':base_count,'groups':16,
                    'scientific_pass':False,'human_message':'The reward-only headroom gate stopped the study; human direction is required before changing tasks.'}
        self.endpoint = self.factory(ROOT/self.params['cpu_python'],module='rwsp.search_endpoint')
        self.workers.append(self.endpoint)
        self.assert_idle(prep)
        prep.close()
        self.selection.add('unchanged', {**BASE,'_template':0,'_bias':[0,0,0]},base_count,0)
        for stage in (self.adapt_decoding, self.adapt_analytic):
            stage(base_count)
            self.ledgers['decoding' if stage == self.adapt_decoding else 'analytic'].close()
        recipes = self.adapt_editor(base_count)
        self.ledgers['editor'].close()
        self.adapt_random(recipes, base_count)
        self.ledgers['random'].close()
        gpu_prep = self.ledger('gpu_preparation', Caps(600,12000,600))
        self.assert_idle(gpu_prep)
        self.gpu = self.launch('lora', 'cuda', gpu_prep)
        self.call(gpu_prep, self.gpu, {'action':'train_start','reward_path':str(self.directory/'reward.jsonl'),
            'output_dir':str(self.output/'lora-checkpoints')},stage='lora_optimizer_prepare',gpu=True)
        gpu_prep.close()
        self.adapt_lora(base_count)
        self.close_worker(self.gpu, self.ledgers['lora'], 'gpu_cleanup', gpu=True)
        self.ledgers['lora'].close()
        return self.checks()

    def close_worker(self, worker, ledger, stage, gpu=False):
        if worker is None or getattr(worker, 'closed', False):
            return
        before = time.monotonic()
        try:
            worker.close()
        except Exception:
            ledger.unknown = True
            raise
        finally:
            elapsed = time.monotonic()-before
            ledger.charge(stage, elapsed, elapsed*self.params['host_logical_cpus'], gpu=gpu,
                          cleanup_cpu_accounting='whole-host conservative upper bound')

    def close(self):
        """Attempt every cleanup and return evidence errors without masking the report."""
        errors, cleanup = [], None
        needs_cleanup = any(not getattr(worker,'closed',False) for worker in self.workers)
        if needs_cleanup:
            try:
                cleanup = self.ledger('failure_or_futility_cleanup', Caps(10, 320, 10))
            except Exception as error:
                errors.append({'stage':'cleanup_ledger_creation','error':str(error)})
        for index, worker in enumerate(reversed(self.workers)):
            if getattr(worker, 'closed', False):
                continue
            try:
                if cleanup is None:
                    worker.close()  # Keep cleaning even when recording costs has failed.
                else:
                    self.close_worker(worker, cleanup, 'worker_cleanup', gpu=worker is self.gpu)
            except Exception as error:
                if cleanup is not None:
                    cleanup.unknown = True
                errors.append({'stage':'worker_cleanup','worker_index':index,'error':str(error)})
        for name, ledger in self.ledgers.items():
            try:
                ledger.close()
            except Exception as error:
                ledger.unknown = True
                errors.append({'stage':'ledger_cleanup','ledger':name,'error':str(error)})
        try:
            self.raw.close()
        except Exception as error:
            errors.append({'stage':'raw_log_cleanup','error':str(error)})
        return errors


def run(protocol_path: Path, output: Path, request: str) -> dict:
    if output.exists():
        raise FileExistsError('output exists; use a new output directory')
    whole_cpu_started, whole_wall_started = time.process_time(), time.monotonic()
    study = None
    try:
        protocol, params, manifest, started = prepare(protocol_path, output)
        if protocol['kind'] != 'phase3_comparison':
            raise ValueError('search requires an activated comparison protocol, not a smoke')
        (output/'request.txt').write_text(request+'\n')
        study = Study(protocol, params, manifest, output, started)
        report = study.run_adaptation()
    except Exception as error:
        gate_failure = isinstance(error,StudyGateFailure)
        report = {'status':'gate_failed' if gate_failure else 'inconclusive','scientific_pass':False,
                  'error_type':type(error).__name__,'error':str(error),
                  'human_message':'The registered gate failed; human direction is required before Phase 4.' if gate_failure else
                  'The study stopped at its first failure. Record this result before changing the protocol.'}
    except BaseException as error:
        # Workers have their own sessions, so Ctrl-C cannot clean them implicitly.
        try:
            cleanup_errors = study.close() if study is not None else []
            write_report(output, {'status':'interrupted','scientific_pass':False,
                'accounting_complete':False,'error_type':type(error).__name__,
                'controller_process_cpu_seconds':time.process_time()-whole_cpu_started,
                'total_seconds':time.monotonic()-whole_wall_started,
                'controller_cpu_scope':'Whole controller process through cleanup; overlaps per-ledger controller charges, not additive.',
                'cleanup_errors':cleanup_errors,'final_consumed':(output/'FINAL-CONSUMED.json').exists(),
                'resource_totals':{name:ledger.totals for name,ledger in study.ledgers.items()} if study else {},
                'human_message':'Interrupted; worker cleanup was attempted. Inspect cleanup errors and record the attempt before any successor.'})
        finally:
            raise error
    if study is not None:
        cleanup_errors = study.close()
        report['control_status'] = study.control_status
        report['resource_totals'] = {name:ledger.totals for name,ledger in study.ledgers.items()}
        accounting_complete = (not cleanup_errors and all(ledger.totals is not None and ledger.valid()
                               for ledger in study.ledgers.values()) and study.remaining_total() > 0)
        report['accounting_complete'] = accounting_complete
        report['total_seconds'] = time.monotonic()-study.started
        if not accounting_complete:
            report.setdefault('reasons',[]).append('post_cleanup_accounting_incomplete_or_over_budget')
            report.update(status='inconclusive',scientific_pass=False,accounting_complete=False,
                          cleanup_errors=cleanup_errors,
                          human_message='Final accounting is incomplete or exceeds the registered budget. Record the negative evidence before any successor.')
    else:
        report.update(stage='preflight_or_initialization',accounting_complete=False,
                      attempt_latch_status='unknown; inspect protocol latch before any successor')
    report['controller_process_cpu_seconds'] = time.process_time()-whole_cpu_started
    report['total_seconds'] = time.monotonic()-whole_wall_started
    report['controller_cpu_scope'] = 'Whole controller process through preflight, statistics and cleanup; overlaps per-ledger controller charges, not additive.'
    report['final_consumed'] = (output/'FINAL-CONSUMED.json').exists()
    return write_report(output,report)
