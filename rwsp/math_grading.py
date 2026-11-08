"""Released answer extraction (MIT, RikiyaT/lm_understand-logs pinned4d09ba6) plus explicit math-verify adapter.

Extraction is copied verbatim from exp8_math/code/mathqa.py. The source deliberately
prefers the last boxed over any fbox, even a later one; retain that behavior.
No mcqa or weightenv import. No unboxed lenient secondary metric is claimed.
"""
import re

def answer_text(text):
    """The text the extraction reads: a stray reasoning block cut off (up to the last '</think>')."""
    if "</think>" in text:
        text = text.split("</think>")[-1].strip()
    return text


_BOX_FORMS = re.compile(r"\\boxed|\\fbox")


def _box_at(text, idx):
    """the content of the box that starts at text[idx] ('\\boxed' or '\\fbox'), or None."""
    key = "\\boxed" if text.startswith("\\boxed", idx) else "\\fbox"
    rest = text[idx + len(key):]
    r = rest.lstrip()
    if r.startswith("{"):   # brace matched, as last_boxed_only_string
        depth = 0
        for k, ch in enumerate(r):
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    out = r[1:k].strip()
                    return out or None
        return None          # not closed (e.g. a response cut inside the box)
    if key == "\\boxed" and rest.startswith(" "):   # '\\boxed 5': up to the next '$' or line end (Qwen's reading)
        out = rest.strip().split("$")[0].split("\n")[0].strip()
        return out or None
    return None


def last_boxed(text):
    """The content of the last box of a text, or None: hendrycks last_boxed_only_string + remove_boxed (the last
    '\\boxed', else the last '\\fbox'; brace matched; an unclosed last box = None), extended to '\\fbox{..}',
    '\\boxed {..}' and '\\boxed 5' (no braces: read up to the next '$' or line end, as Qwen's evaluation reads it).
    An empty box = None."""
    idx = text.rfind("\\boxed")
    if idx < 0:
        idx = text.rfind("\\fbox")
        if idx < 0:
            return None
    return _box_at(text, idx)


def extract(text):
    """(answer or None, number of boxes in the text)."""
    t = answer_text(text)
    return last_boxed(t), len(_BOX_FORMS.findall(t))


def is_correct(pred: str | None, gold: str) -> bool:
    from math_verify import parse, verify
    if pred is None:
        return False
    expected = parse("\\boxed{" + gold + "}", parsing_timeout=5)
    actual = parse("\\boxed{" + pred + "}", parsing_timeout=5)
    if not expected or not actual:
        return False
    return bool(verify(expected, actual, timeout_seconds=5))


def grade(text: str, gold: str) -> dict:
    pred, count = extract(text)
    return {"prediction": pred, "boxes": count, "correct": is_correct(pred, gold)}
