"""Private literal binding construction; no I/O and no caller-selected profile."""
from dataclasses import dataclass
from types import MappingProxyType
from . import rocm_prepare_narrow_contract as _literal
from . import rocm_prepare_diagnostic_v3_contract as _diagnostic_v3_literal
from . import rocm_prepare_early_v4_contract as _early_v4_literal
from . import rocm_prepare_closure_v5_contract as _closure_v5_literal


def _freeze(value):
    if isinstance(value, dict):
        return MappingProxyType({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(_freeze(item) for item in value)
    return value


def _thaw(value):
    if isinstance(value, MappingProxyType):
        return {key: _thaw(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_thaw(item) for item in value]
    return value


@dataclass(frozen=True)
class _Binding:
    _values: tuple

    def __getattr__(self, name):
        for key, value in self._values:
            if key == name:
                return value
        raise AttributeError('unknown fixed binding member')

    def fixed_protocol(self):
        return _thaw(self.TABLE)


_SUCCESSOR = _Binding(tuple((key, _freeze(value)) for key, value in vars(_literal).items()
                           if key.isupper()) + (('TABLE', _freeze(_literal.fixed_protocol())),))
_DIAGNOSTIC_V3 = _Binding(tuple((key, _freeze(value)) for key, value in vars(_diagnostic_v3_literal).items()
                               if key.isupper()) + (('TABLE', _freeze(_diagnostic_v3_literal.fixed_protocol())),))
_EARLY_V4 = _Binding(tuple((key, _freeze(value)) for key, value in vars(_early_v4_literal).items()
                          if key.isupper()) + (('TABLE', _freeze(_early_v4_literal.fixed_protocol())),))
_CLOSURE_V5 = _Binding(tuple((key, _freeze(value)) for key, value in vars(_closure_v5_literal).items()
                            if key.isupper()) + (('TABLE', _freeze(_closure_v5_literal.fixed_protocol())),))
_ALLOWED = (_SUCCESSOR, _DIAGNOSTIC_V3, _EARLY_V4, _CLOSURE_V5)


def _require(binding):
    if not any(binding is allowed for allowed in _ALLOWED):
        raise PermissionError('fixed successor binding required')
