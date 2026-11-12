"""Call-local, fixed closure reasons; never inspect or annotate an exception."""
from contextvars import ContextVar


_VALUE_REASONS = frozenset('''selected_link_cycle system_link_boundary system_entry_kind
system_alias_length system_alias_encoding elf_identity_before elf_identity_after
selected_core_entry selected_core_file selected_core_soname private_name_conflict external_not_elf
elf_range elf_short_read elf_string_offset elf_string_termination elf_program_table
elf_address_mapping elf_dynamic_tables elf_dynamic_alignment elf_dynamic_termination
elf_duplicate_tag elf_version_requirements elf_version_cycle elf_version_entry
elf_aux_cycle_budget elf_aux_chain elf_version_chain elf_header elf_type elf_interpreters
elf_missing_strings elf_duplicate_dependency elf_string_encoding path_shape path_name_policy
path_encoding directory_policy directory_canonical file_policy link_missing link_traversal
link_cycle inventory_budget'''.split())
_REASONS = {code: frozenset(('ValueError',)) for code in _VALUE_REASONS}
_REASONS.update({
    'elf_struct_decode': frozenset(('RuntimeError',)),
    'deadline': frozenset(('TimeoutError',)),
    'omitted_input': frozenset(('OmittedInputError',)),
    'omission_contract': frozenset(('OmissionContractError',)),
    'input_io': frozenset(('PermissionError', 'FileNotFoundError', 'FileExistsError', 'OSError')),
    'system_io': frozenset(('PermissionError', 'FileNotFoundError', 'FileExistsError', 'OSError')),
})
_cursor = ContextVar('rocm_closure_diagnostic', default=None)


class _Scope:
    """A fresh cursor, cleared even on BaseException or reporting failure.

    While pending, the single exception reference may retain traceback frames and
    their locals. No frame or exception data is inspected or serialized.
    """
    def __enter__(self):
        self.cursor = [None, None]
        self.token = _cursor.set(self.cursor)
        return self

    def __exit__(self, *ignored):
        self.cursor[0] = self.cursor[1] = None
        _cursor.reset(self.token)
        return False


def scope():
    return _Scope()


def active():
    try:
        return _cursor.get() is not None
    except BaseException:
        return False


def valid(reason, stage, category):
    """Validate only exact builtin strings against the closed table."""
    return (type(reason) is str and type(stage) is str and stage == 'closure'
            and type(category) is str and category in _REASONS.get(reason, ()))


def tag(error, code):
    """Return the identical error; a broader catch cannot overwrite its tag."""
    try:
        cursor = _cursor.get()
        if cursor is not None:
            if type(code) is not str or code not in _REASONS:
                cursor[0] = cursor[1] = None
            elif cursor[0] is not error:
                cursor[0], cursor[1] = error, code
    except BaseException:
        # Diagnostics must not replace the original failure.
        return error
    return error


def take(error, stage, category):
    """Consume once; recovered or different errors cannot inherit a reason."""
    try:
        cursor = _cursor.get()
        if cursor is None:
            return None
        pending, code = cursor
        cursor[0] = cursor[1] = None
        return code if pending is error and valid(code, stage, category) else None
    except BaseException:
        return None
