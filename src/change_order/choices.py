"""Reads printed options, such as "[X] Approved [ ] Rejected", to find the one that is ticked."""

import re
from collections.abc import Mapping
from typing import TypeVar

from .evidence import words

Option = TypeVar("Option", bound=str)
Options = Mapping[Option, frozenset[str]]  # each option, and the words that name it

TICK = r"[✓✔☑☒]|\(\s*x\s*\)|\[\s*x\s*\]|(?<![^\W_])x(?![^\W_])"
EMPTY_BOX = r"[☐□]|\(\s*\)|\[\s*\]"
BOX = re.compile(f"{TICK}|{EMPTY_BOX}", re.IGNORECASE)


def has_box(text: str) -> bool:
    return bool(BOX.search(text))


def named_options(text: str, options: Options[Option]) -> set[Option]:
    present = set(words(text))
    return {option for option, names in options.items() if names & present}


def ticked_option(line: str, options: Options[Option]) -> Option | None:
    """The one ticked option, or None if it is unclear which label the tick belongs to."""
    labels = "|".join(sorted(frozenset().union(*options.values())))
    choice_token = rf"(?P<tick>{TICK})|(?P<empty_box>{EMPTY_BOX})|(?P<label>\b(?:{labels})\b)"
    tokens = list(re.finditer(choice_token, line, re.IGNORECASE))
    ticks = [index for index, token in enumerate(tokens) if token["tick"]]
    if len(ticks) != 1:
        return None
    tick = ticks[0]
    reversed_tokens, reversed_tick = tokens[::-1], len(tokens) - 1 - tick
    if _tick_owns_next_label(tokens, tick):
        label = tokens[tick + 1]["label"]
    elif _tick_owns_next_label(reversed_tokens, reversed_tick):
        label = tokens[tick - 1]["label"]
    else:
        return None
    return named_options(label, options).pop()


def _tick_owns_next_label(tokens: list[re.Match[str]], tick: int) -> bool:
    """Every option has a box in front of it, or the only mark is a tick in front of them all."""
    is_label = [bool(token["label"]) for token in tokens]
    every_option_has_a_box = is_label == [False, True] * (len(tokens) // 2)
    only_a_leading_tick = tick == 0 and len(tokens) > 1 and all(is_label[1:])
    return every_option_has_a_box or only_a_leading_tick
