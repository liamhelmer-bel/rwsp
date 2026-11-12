"""Synthetic evidence reducer. No dispatch, process handles or mutation authority."""
import re

_UNIT = 'rwsp-phase4-rocm-image-metadata-v1.service'
_CGROUP = '/system.slice/' + _UNIT
_MAX_EVENTS = 256
_HAZARDS = {'partial_iidfile', 'ambiguous_launch', 'changed_unit_identity',
            'changed_object_identity', 'late_descendant', 'surviving_pause',
            'surviving_conmon', 'unreaped_root_helper', 'unproven_object_ownership'}
_ORDER = ('consumed', 'unit_requested', 'ownership', 'clients', 'objects', 'image', 'terminal', 'absence')


def _event_fields(event, fields):
    if type(event) is not dict or set(event) != {'kind'} | set(fields):
        raise ValueError('unexpected synthetic evidence fields')


def _identifier(value, length):
    if not isinstance(value, str) or not re.fullmatch('[0-9a-f]{' + str(length) + '}', value):
        raise ValueError('invalid synthetic identity')
    return value


def _boolean(value):
    if type(value) is not bool:
        raise ValueError('evidence boolean required')
    return value


def _identity_list(rows):
    if type(rows) is not list or not 1 <= len(rows) <= 128:
        raise ValueError('bounded client identities required')
    seen = set()
    for row in rows:
        if type(row) is not dict or set(row) != {'pid', 'start_time'}:
            raise ValueError('invalid client identity fields')
        pair = (row['pid'], row['start_time'])
        if any(type(value) is not int or value <= 0 for value in pair) or pair in seen:
            raise ValueError('invalid or duplicate client identity')
        seen.add(pair)


class _Evidence:
    def __init__(self):
        self.next = 0
        self.invocation = None
        self.object_ids = None
        self.reasons = []
        self.counters = {'cpu_nsec': None, 'memory_peak': None}

    def accept(self, event):
        if type(event) is not dict or not isinstance(event.get('kind'), str):
            raise ValueError('malformed synthetic event')
        if event['kind'] == 'hazard':
            _event_fields(event, {'reason'})
            if not isinstance(event['reason'], str) or event['reason'] not in _HAZARDS:
                raise ValueError('unknown hazard')
            self.reasons.append(event['reason'])
            return
        if self.next >= len(_ORDER) or event['kind'] != _ORDER[self.next]:
            raise ValueError('contradictory or out-of-order evidence')
        getattr(self, event['kind'])(event)
        self.next += 1

    def consumed(self, event):
        _event_fields(event, {'exclusive'})
        if not _boolean(event['exclusive']):
            self.reasons.append('attempt_not_exclusive')

    def unit_requested(self, event):
        _event_fields(event, {'unit', 'preexisting'})
        if event['unit'] != _UNIT:
            raise ValueError('unit is not fixed fixture unit')
        if _boolean(event['preexisting']):
            self.reasons.append('preexisting_unit_no_mutation_authority')

    def ownership(self, event):
        _event_fields(event, {'invocation_id', 'cgroup', 'verified'})
        self.invocation = _identifier(event['invocation_id'], 32)
        verified = _boolean(event['verified'])
        if event['cgroup'] != _CGROUP or not verified:
            self.reasons.append('unverified_unit_ownership')

    def clients(self, event):
        _event_fields(event, {'identities', 'ownership_verified'})
        _identity_list(event['identities'])
        if not _boolean(event['ownership_verified']):
            self.reasons.append('unverified_client_ownership')

    def objects(self, event):
        _event_fields(event, {'ids', 'ownership_verified'})
        rows = event['ids']
        if type(rows) is not list or not 1 <= len(rows) <= 4:
            raise ValueError('bounded exact engine object IDs required')
        self.object_ids = [_identifier(value, 64) for value in rows]
        if len(set(rows)) != len(rows):
            raise ValueError('duplicate object IDs')
        if not _boolean(event['ownership_verified']):
            self.reasons.append('unproven_object_ownership')

    def image(self, event):
        _event_fields(event, {'config_id', 'diff_ids', 'verified'})
        _identifier(event['config_id'], 64)
        if type(event['diff_ids']) is not list or not 1 <= len(event['diff_ids']) <= 128:
            raise ValueError('bounded ordered diffIDs required')
        for value in event['diff_ids']:
            _identifier(value, 64)
        if not _boolean(event['verified']):
            self.reasons.append('unverified_image_identity')

    def terminal(self, event):
        _event_fields(event, {'invocation_id', 'object_ids', 'exit_code', 'counters'})
        if event['invocation_id'] != self.invocation or event['object_ids'] != self.object_ids:
            self.reasons.append('changed_terminal_identity')
        if type(event['exit_code']) is not int:
            raise ValueError('terminal exit code must be integer')
        if event['exit_code'] != 0:
            self.reasons.append('terminal_failure')
        if type(event['counters']) is not dict or set(event['counters']) != set(self.counters):
            raise ValueError('unexpected accounting schema')
        for name, value in event['counters'].items():
            if value is not None and (type(value) is not int or value < 0):
                raise ValueError('accounting must be nonnegative integer or null')
            self.counters[name] = value

    def absence(self, event):
        fields = {'invocation_id', 'unit_inactive', 'cgroup_empty', 'clients_absent',
                  'pause_absent', 'conmon_absent', 'helpers_absent', 'objects_empty', 'independent'}
        _event_fields(event, fields)
        if event['invocation_id'] != self.invocation:
            self.reasons.append('changed_absence_identity')
        for name in fields - {'invocation_id'}:
            if not _boolean(event[name]):
                self.reasons.append('absence_unproven:' + name)


def reduce_fixture_events(events):
    """Reduce only synthetic bounded evidence; success never authorizes execution."""
    if type(events) is not list or len(events) > _MAX_EVENTS:
        raise ValueError('bounded synthetic event list required')
    evidence = _Evidence()
    for event in events:
        evidence.accept(event)
    if evidence.next != len(_ORDER):
        evidence.reasons.append('missing_required_evidence')
    success = not evidence.reasons
    return {'status': 'success' if success else 'cleanup_incomplete', 'success': success,
            'retry_authorized': False, 'mutation_authorized': False, 'executable': False,
            'counters': evidence.counters, 'reasons': evidence.reasons}
