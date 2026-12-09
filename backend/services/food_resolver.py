"""
Food resolution: map basket inputs (food IDs or names) to catalogue foods.

A wrong match is worse than no match: scoring "whole milk" as yoghurt gives a
confident answer about a food the user never chose. So resolution is
deliberately conservative:

1. An exact food ID (case-insensitive) always wins.
2. An exact full food name (ignoring case and punctuation) wins.
3. Otherwise a name is accepted only when exactly one food's base name (the
   part before any brackets) is fully contained in the input, every input
   word appears somewhere in that food's name, and no more specific variant
   competes. "whole milk" -> "Milk (whole, 3.25% fat)": the yoghurts only
   mention whole milk inside their brackets, so they do not compete.
4. Anything else is returned unscored with a "did you mean" list: ambiguous
   inputs ("milk", "rice", "chicken") list the candidates, unknown inputs list
   the closest spellings, if any.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass

MAX_SUGGESTIONS = 5

# Words that carry no identity ("Oat Milk also available").
_STOPWORDS = {"also", "available", "and", "of", "the", "a", "with", "in"}


def _singular(word: str) -> str:
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith("oes"):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def _tokens(text: str) -> set[str]:
    words = re.sub(r"[^a-z0-9]+", " ", text.lower()).split()
    return {_singular(w) for w in words if w not in _STOPWORDS}


def _normalise(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.lower()).split())


def _base_name(name: str) -> str:
    return re.split(r"[(\[]", name, maxsplit=1)[0]


@dataclass(frozen=True)
class _Food:
    food_id: str
    name: str
    full: str          # normalised full name
    base: set[str]     # tokens of the name before any brackets
    all: set[str]      # tokens of the whole name


class FoodResolver:
    def __init__(self, foods: list[tuple[str, str]]):
        """foods: (food_id, food_name) pairs from the catalogue."""
        self._foods = [
            _Food(str(fid), str(name), _normalise(str(name)),
                  _tokens(_base_name(str(name))), _tokens(str(name)))
            for fid, name in foods
        ]
        self._by_id = {f.food_id.upper(): f for f in self._foods}
        self._by_full = {}
        for f in self._foods:
            self._by_full.setdefault(f.full, []).append(f)

    @staticmethod
    def _ref(food: _Food) -> dict:
        return {"food_id": food.food_id, "food_name": food.name}

    def resolve_one(self, raw: str) -> dict:
        """
        Returns {"input", "status": "resolved", "food_id", "food_name", "match"}
        or {"input", "status": "unmatched", "reason", "did_you_mean": [...]}.
        """
        text = str(raw).strip()
        if text.upper() in self._by_id:
            f = self._by_id[text.upper()]
            return {"input": text, "status": "resolved", "match": "id", **self._ref(f)}

        exact = self._by_full.get(_normalise(text), [])
        if len(exact) == 1:
            return {"input": text, "status": "resolved", "match": "name", **self._ref(exact[0])}

        query = _tokens(text)
        if not query:
            return {"input": text, "status": "unmatched", "reason": "unknown", "did_you_mean": []}

        strong, competing, weak = [], [], []
        for f in self._foods:
            if not query <= f.all and not query <= f.base:
                continue
            if f.base <= query:
                strong.append(f)        # base name fully typed
            elif query <= f.base:
                competing.append(f)     # a more specific variant ("White Rice" for "rice")
            else:
                weak.append(f)          # matched only via bracketed detail

        if len(strong) == 1 and not competing:
            return {"input": text, "status": "resolved", "match": "name", **self._ref(strong[0])}

        candidates = strong + competing + weak
        if candidates:
            return {
                "input": text, "status": "unmatched", "reason": "ambiguous",
                "did_you_mean": [self._ref(f) for f in candidates[:MAX_SUGGESTIONS]],
            }

        close = difflib.get_close_matches(
            _normalise(text), [f.full for f in self._foods], n=MAX_SUGGESTIONS, cutoff=0.6,
        )
        suggestions = [self._ref(self._by_full[c][0]) for c in close]
        return {"input": text, "status": "unmatched", "reason": "unknown", "did_you_mean": suggestions}

    def resolve(self, inputs: list[str]) -> tuple[list[dict], list[dict]]:
        """Resolve a basket. Returns (resolved, unmatched), input order kept."""
        resolved, unmatched = [], []
        for raw in inputs:
            r = self.resolve_one(raw)
            if r["status"] == "resolved":
                r.pop("status")
                resolved.append(r)
            else:
                r.pop("status")
                unmatched.append(r)
        return resolved, unmatched
