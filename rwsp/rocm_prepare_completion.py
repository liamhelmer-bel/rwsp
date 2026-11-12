"""Metadata-only strict omission completion checks; never reads a runtime report."""
from .targets import canonical_json

_SELECTORS = (('cpython', 'file', '274618a06b90791d8192f28560641faadaa749e951bdc16049f99100376628f7'),
              ('rocm', 'directory', '3b2bbe1a5c466e86197dde5e3328281cb05b507be3298538dbdc5ed59e3743f3'))
_REPORT_SHA = '235b17bb01511e864ea19753c4dbbc018b3e94115067ece06db3a9ee0402f59e'


def omission_contract(value):
    expected = {'version': 1, 'scope': 'omission-limited', 'report_sha256': _REPORT_SHA,
                'report_size_bytes': 2135, 'observed_omitted_entries': 2,
                'omitted_payload_bytes_charged': 0, 'descendant_count': None,
                'descendant_bytes': None, 'diagnostic_coverage': 'incomplete'}
    if not isinstance(value, dict) or set(value) != set(expected) | {'selectors'}:
        raise ValueError('omission metadata schema')
    if canonical_json({key: value[key] for key in expected}) != canonical_json(expected):
        raise ValueError('omission metadata constants')
    selectors = value['selectors']
    if not isinstance(selectors, list) or len(selectors) != 2:
        raise ValueError('omission selector count')
    for row, (label, action, digest) in zip(selectors, _SELECTORS):
        if (not isinstance(row, dict) or set(row) != {'root', 'action', 'selector_sha256', 'stat_only_identity'}
                or row['root'] != label or row['action'] != action or row['selector_sha256'] != digest):
            raise ValueError('omission selector identity')
        stat = row['stat_only_identity']
        if not isinstance(stat, list) or len(stat) != 9 or any(type(v) is not int or v < 0 for v in stat):
            raise ValueError('omission stat identity')


def decode_protocol_omissions(value):
    """Decode the two literal TOML sentinels without changing runtime validation."""
    keys = {'version', 'scope', 'report_sha256', 'report_size_bytes',
            'observed_omitted_entries', 'omitted_payload_bytes_charged',
            'descendant_count', 'descendant_bytes', 'diagnostic_coverage', 'selectors'}
    if not isinstance(value, dict) or set(value) != keys:
        raise ValueError('protocol omission schema')
    for field in ('descendant_count', 'descendant_bytes'):
        if type(value[field]) is not str or value[field] != 'unknown':
            raise ValueError('protocol omission sentinel')
    decoded = {**value, 'descendant_count': None, 'descendant_bytes': None}
    omission_contract(decoded)
    return decoded


def validate(complete, manifest, manifest_bytes, admission, c, digest):
    if not isinstance(complete, dict) or not isinstance(manifest, dict):
        raise ValueError('API completion object schema')
    omission_contract(admission['omissions'])
    if (type(manifest.get('schema_version')) is not int or manifest['schema_version'] != 2
            or canonical_json(manifest.get('omissions')) != canonical_json(admission['omissions'])
            or complete.get('status') != 'complete' or complete.get('attempt_id') != c.ATTEMPT
            or manifest.get('attempt_id') != c.ATTEMPT
            or manifest.get('preparation_source_commit') != admission['execution_head']
            or complete.get('manifest_sha256') != digest(manifest_bytes)
            or type(complete.get('manifest_size_bytes')) is not int
            or complete['manifest_size_bytes'] != len(manifest_bytes)
            or complete.get('image_id', 'missing') is not None
            or complete.get('build_executable') is not False):
        raise ValueError('API completion metadata binding failed')
