"""Hash-checked, review-only ontology proposals. Never edits the knowledge graph."""
from copy import deepcopy
from datetime import date
import hashlib
import json
from pathlib import Path
import re
import tomllib

from ontology.validate import check, load
from .remote import _relative, _trusted_file, verify_artifacts
from .run_spec import identifier
from .targets import canonical_json, read_regular, require_hash, strict_json


def _toml_fragment(nodes, edges):
    lines = ['# DRAFT ONLY: requires trusted evidence review before authoritative inclusion.']
    for kind, records in (('nodes', nodes), ('edges', edges)):
        for record in records:
            lines.append(f'\n[[{kind}]]')
            for key, value in record.items():
                lines.append(f'{key} = {json.dumps(value, ensure_ascii=True)}')
    return '\n'.join(lines) + '\n'


def _read_verified(artifact_root, files, name):
    """Recheck consumed bytes against the snapshot, refusing post-verify drift."""
    payload = read_regular(_trusted_file(artifact_root, name), 1048576)
    record = files[name]
    if len(payload) != record['size_bytes'] or hashlib.sha256(payload).hexdigest() != record['sha256']:
        raise ValueError('artifact changed after verification')
    return strict_json(payload)


def _validate_ledger(ledger):
    if not isinstance(ledger, dict) or type(ledger.get('schema_version')) is not int or ledger['schema_version'] != 1:
        raise ValueError('invalid ledger schema')
    if ledger.get('status') not in ('ok', 'error') or type(ledger.get('accounting_complete')) is not bool:
        raise ValueError('invalid ledger status/accounting')
    if ledger['status'] == 'ok' and not ledger['accounting_complete']:
        raise ValueError('successful ledger without complete accounting')


def _source_protocol(provenance, root, protocol_path, experiment_id):
    if not isinstance(provenance, dict) or not isinstance(provenance.get('source'), dict):
        raise ValueError('invalid provenance')
    source = provenance['source']
    commit = source.get('commit')
    if not isinstance(commit, str) or not re.fullmatch('[0-9a-f]{40}', commit):
        raise ValueError('invalid source commit')
    pins = source.get('files')
    if not isinstance(pins, dict) or not 1 <= len(pins) <= 4096:
        raise ValueError('invalid source pins')
    for name, digest in pins.items():
        _relative(name)
        require_hash(digest)
    require_hash(source.get('tracked_sha256'))
    if hashlib.sha256(canonical_json(pins)).hexdigest() != source['tracked_sha256']:
        raise ValueError('source pins digest mismatch')
    _relative(protocol_path)
    protocol_bytes = read_regular(_trusted_file(root, protocol_path), 65536)
    protocol_hash = hashlib.sha256(protocol_bytes).hexdigest()
    if provenance.get('protocol_sha256') != protocol_hash or pins.get(protocol_path) != protocol_hash:
        raise ValueError('source protocol identity mismatch')
    protocol = tomllib.loads(protocol_bytes.decode('utf-8'))
    if protocol.get('experiment_id') != experiment_id:
        raise ValueError('protocol experiment mismatch')
    return commit, protocol_hash


def draft_ontology(artifact_root, repository_root, *, experiment_id, run_id, recorded, protocol_path):
    """Produce validated proposals, not verified scientific results or accepted evidence.

    Hashes establish artifact integrity, not the truth of producer claims. The caller
    must separately review provenance and measurements before copying any proposal.
    """
    identifier(experiment_id)
    identifier(run_id)
    date.fromisoformat(recorded)
    root = Path(repository_root)
    verified = verify_artifacts(artifact_root)
    files = verified['manifest']['files']
    if not {'ledger.json', 'provenance.json'} <= set(files):
        raise ValueError('ledger and provenance required')
    ledger = _read_verified(artifact_root, files, 'ledger.json')
    provenance = _read_verified(artifact_root, files, 'provenance.json')
    _validate_ledger(ledger)
    commit, protocol_hash = _source_protocol(provenance, root, protocol_path, experiment_id)
    graph = load(root)
    experiments = [node for node in graph['nodes'] if node['id'] == experiment_id and node['type'] == 'Experiment']
    if len(experiments) != 1 or protocol_path not in experiments[0]['sources']:
        raise ValueError('authoritative source Experiment/protocol missing')
    run_node_id, result_node_id = f'run-{run_id}', f'result-{run_id}'
    # A hash match does not authenticate a producer or its code. These evidence
    # fields are proposed ontology typing only, confined to the draft envelope.
    common = {'evidence': 'measured_local', 'recorded': recorded,
              'sources': [protocol_path]}
    nodes = [dict(common, id=run_node_id, type='Run', label=f'DRAFT unreviewed run {run_id}',
                  detail=f'DRAFT ONLY; producer claims require trusted review. Source commit {commit}; protocol {protocol_hash}; artifact ledger {verified["manifest_sha256"]}. Artifact integrity verified; source execution and measurements not independently authenticated.'),
             dict(common, id=result_node_id, type='Result', label=f'DRAFT unreviewed outcome {run_id}',
                  detail=f'DRAFT ONLY; producer reports status={ledger["status"]}, accounting_complete={ledger["accounting_complete"]}. No metrics, efficacy, scientific pass or Phase3 gate conclusion accepted. Missing values remain missing; inspect immutable ledger and verifier evidence before promotion.')]
    edges = [{'subject': run_node_id, 'predicate': 'part_of', 'object': experiment_id},
             {'subject': result_node_id, 'predicate': 'derived_from', 'object': run_node_id}]
    combined = deepcopy(graph)
    combined.setdefault('nodes', []).extend(nodes)
    combined.setdefault('edges', []).extend(edges)
    errors = check(combined, root)
    if errors:
        raise ValueError('combined ontology invalid: ' + '; '.join(errors))
    return {'schema_version': 1, 'draft_only': True, 'requires_trusted_review': True,
            'authoritative_graph_modified': False, 'artifact_manifest_sha256': verified['manifest_sha256'],
            'source_commit': commit, 'nodes': nodes, 'edges': edges,
            'toml': _toml_fragment(nodes, edges)}
