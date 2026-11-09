"""One-way selection/final lifecycle; final access never chooses a candidate."""
import os
from pathlib import Path

from .targets import canonical_json, strict_json


class Selection:
    def __init__(self, output: Path):
        self.output = output
        self.candidates = {}
        self.frozen = False

    def add(self, arm: str, candidate: dict, reward_count: int, cost: float, *, real_edit=False):
        if self.frozen or type(reward_count) is not int or not 0 <= reward_count <= 16:
            raise ValueError('selection frozen or invalid reward count')
        previous = self.candidates.get(arm)
        row = {'candidate': candidate, 'reward_count': reward_count, 'cost': cost, 'real_edit': real_edit}
        # Baseline candidates are registered first; an equal-score edit cannot displace base.
        if previous is None or reward_count > previous['reward_count']:
            self.candidates[arm] = row
        elif reward_count == previous['reward_count'] and previous['real_edit'] and cost < previous['cost']:
            self.candidates[arm] = row

    def freeze(self) -> Path:
        if self.frozen:
            raise ValueError('selection already frozen')
        path = self.output / 'selection.json'
        with path.open('xb') as stream:
            stream.write(canonical_json(self.candidates))
            stream.flush()
            os.fsync(stream.fileno())
        self.frozen = True
        return path

    def held_out(self, base: int, counts: dict) -> dict:
        if not self.frozen or set(counts) != set(self.candidates):
            raise ValueError('held_out requires complete frozen selection')
        flags = {arm: {'accepted': count >= base - 1, 'held_out_count': count,
                       'reporting_fallback': 'base' if count < base - 1 else None}
                 for arm, count in counts.items()}
        with (self.output / 'held-out.json').open('xb') as stream:
            stream.write(canonical_json(flags))
            stream.flush()
            os.fsync(stream.fileno())
        return flags


def consume_final(output: Path, selection_path: Path, split_manifest_sha256: str) -> None:
    if not selection_path.is_file() or not (output / 'held-out.json').is_file():
        raise ValueError('selection and held_out checks must precede final')
    # Durable exclusive latch precedes even opening final inputs. Failures consume all keys.
    with (output / 'FINAL-CONSUMED.json').open('xb') as stream:
        stream.write(canonical_json({'manifest_sha256': split_manifest_sha256,
                                    'selection': strict_json(selection_path.read_bytes())}))
        stream.flush()
        os.fsync(stream.fileno())


def write_report(output: Path, report: dict) -> dict:
    """Persist one report, including failures before preparation creates output."""
    output.mkdir(parents=True, exist_ok=True)
    with (output/'report.json').open('xb') as stream:
        stream.write(canonical_json(report))
        stream.flush()
        os.fsync(stream.fileno())
    directory = os.open(output, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)
    return report
