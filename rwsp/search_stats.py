"""Preregistered grouped final analysis; missing scores never become failures."""
import math
import random

CONTROLS = ("unchanged", "decoding", "random", "analytic", "lora")
ARMS = ("editor",) + CONTROLS
BINS = ("0", "1-2", "3-9", "10-30")


def group_scores(rows: list[dict], predictions: dict[str, str], membership: dict) -> dict[str, bool]:
    """Require exactly two complete, distinct examples for every semantic group."""
    by_id = {row["id"]: row for row in rows}
    expected = [item for info in membership.values() for item in info["ids"]]
    if len(by_id) != len(rows) or len(expected) != len(set(expected)):
        raise ValueError("duplicate example ID")
    if set(expected) != set(by_id) or set(predictions) != set(by_id):
        raise ValueError("incomplete or unexpected example predictions")
    if any(label not in ("A", "B", "C") for label in predictions.values()):
        raise ValueError("missing or invalid prediction label")
    scores = {}
    for key, info in membership.items():
        ids = info["ids"]
        if len(ids) != 2 or by_id[ids[0]]["input"] == by_id[ids[1]]["input"]:
            raise ValueError("each group needs two distinct examples")
        scores[key] = all(predictions[item] == by_id[item]["answer"] for item in ids)
    return scores


def exact_superiority(wins: int, losses: int) -> float:
    """P(X >= wins | discordant, null p=1/2), editor-greater direction."""
    if any(type(value) is not int or value < 0 for value in (wins, losses)):
        raise ValueError("discordance counts must be nonnegative integers")
    discordant = wins+losses
    return sum(math.comb(discordant, index) for index in range(wins, discordant+1)) / 2**discordant


def holm(pvalues: dict[str, float]) -> dict[str, float]:
    """Monotone Holm adjusted values over the complete five-test family."""
    if set(pvalues) != set(CONTROLS):
        raise ValueError("the complete five-control family is required")
    if any(not math.isfinite(value) or not 0 <= value <= 1 for value in pvalues.values()):
        raise ValueError("invalid p-value")
    ordered = sorted(pvalues, key=lambda name: (pvalues[name], name))
    adjusted, previous = {}, 0.0
    for index, name in enumerate(ordered):
        previous = max(previous, min(1.0, (len(ordered)-index)*pvalues[name]))
        adjusted[name] = previous
    return adjusted


def _comparison(editor: dict, control: dict, seed: int) -> dict:
    differences = [int(editor[key])-int(control[key]) for key in sorted(editor)]
    wins, losses = differences.count(1), differences.count(-1)
    rng = random.Random(seed)
    count = len(differences)
    resamples = sorted(sum(rng.choices(differences, k=count))/count for _ in range(10000))
    return {"wins": wins, "losses": losses, "difference": sum(differences)/count,
            "p_editor_greater": exact_superiority(wins, losses),
            "approximate_group_bootstrap_ci95": [resamples[249], resamples[9749]],
            "bootstrap_samples": 10000, "bootstrap_seed": seed}


def _complete(scores: dict, group_bins: dict) -> bool:
    if not isinstance(scores, dict) or set(scores) != set(ARMS):
        return False
    for values in scores.values():
        if not isinstance(values, dict) or set(values) != set(group_bins):
            return False
        if any(type(value) is not bool for value in values.values()):
            raise ValueError("group scores must be observed booleans, never missing or numeric")
    return True


def summarize_final(scores_by_arm: dict, group_bins: dict, *, real_edit: bool,
                    held_out_passed: bool, accounting_complete: bool = False,
                    bootstrap_seed: int = 0) -> dict:
    """Compare all frozen pre-rejection controls; no fallback final selection.

    Incomplete final data has no accuracy/effect/partial aggregate. The caller
    consumes the entire final split even when this function returns incomplete.
    """
    if any(type(flag) is not bool for flag in (real_edit, held_out_passed, accounting_complete)):
        raise ValueError("scientific gate flags must be explicit booleans")
    if len(group_bins) != 64 or any(list(group_bins.values()).count(label) != 16 for label in BINS):
        raise ValueError("final analysis requires 64 groups with 16 in each fixed bin")
    if not _complete(scores_by_arm, group_bins):
        return {"complete": False, "scientific_pass": False, "status": "inconclusive",
                "reasons": ["incomplete_final"], "accuracy": None, "comparisons": None,
                "unchanged_per_bin": None}
    comparisons = {arm: _comparison(scores_by_arm["editor"], scores_by_arm[arm], bootstrap_seed)
                   for arm in CONTROLS}
    corrected = holm({arm: result["p_editor_greater"] for arm, result in comparisons.items()})
    for arm, value in corrected.items():
        comparisons[arm]["p_holm"] = value
    reasons = _gate_reasons(comparisons, real_edit, held_out_passed, accounting_complete)
    accuracy = {arm: {"correct_groups": sum(values.values()), "groups": 64,
                      "fraction": sum(values.values())/64} for arm, values in scores_by_arm.items()}
    per_bin = {}
    for label in BINS:
        correct = sum(scores_by_arm["unchanged"][key] for key, value in group_bins.items() if value == label)
        per_bin[label] = {"correct_groups": correct, "groups": 16, "fraction": correct/16}
    return {"complete": True, "scientific_pass": not reasons,
            "status": "pass" if not reasons else "inconclusive", "reasons": reasons,
            "accuracy": accuracy, "comparisons": comparisons, "unchanged_per_bin": per_bin,
            "analysis_unit": "both-variants-correct semantic group", "final_groups": 64,
            "direction": "editor greater than control", "family_size": 5}


def _gate_reasons(comparisons: dict, real_edit: bool, accepted: bool, accounted: bool) -> list[str]:
    reasons = []
    if not real_edit:
        reasons.append("no_nonbase_validated_editor_edit")
    if not accepted:
        reasons.append("editor_held_out_rejected")
    if not accounted:
        reasons.append("incomplete_compute_accounting")
    for arm in ("unchanged", "decoding", "random", "lora"):
        result = comparisons[arm]
        if result["difference"] < .05 or result["p_holm"] > .05:
            reasons.append(f"no_corrected_minimum_superiority_vs_{arm}")
    if comparisons["analytic"]["difference"] < 0:
        reasons.append("analytic_descriptive_regression")
    return reasons
