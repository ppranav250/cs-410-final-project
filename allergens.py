import json
import re
from pathlib import Path

from normalize import normalize_line

LEXICON_PATH = Path(__file__).resolve().parent / "allergen_lexicon.json"

SEGMENT_SPLIT_PATTERN = re.compile(r"[,;/()\[\]]|\bor\b", re.IGNORECASE)


def load_lexicon():
    with open(LEXICON_PATH) as lexicon_file:
        return json.load(lexicon_file)


def contains_phrase(text, phrase):
    padded = " " + text + " "
    return (" " + phrase + " ") in padded


def remove_exceptions(text, exceptions):
    padded = " " + text + " "
    for exception in exceptions:
        padded = padded.replace(" " + exception + " ", " ")
    return padded.strip()


def split_segments(line):
    """Split an ingredient line into the parts a free-of marker can apply to.

    Lines are split on commas, semicolons, slashes, parentheses, brackets and
    the word "or", so "milk (or non-dairy alternative)" yields the milk and the
    alternative as separate segments. "and" is not a separator because it is
    part of names such as "half and half".
    """
    segments = []
    for segment in SEGMENT_SPLIT_PATTERN.split(line):
        if segment.strip() != "":
            segments.append(segment)
    return segments


def tag_line(text, lex, free_of):
    found = set()
    for allergen in lex:
        if allergen in free_of:
            continue
        checked_text = text
        if "exceptions" in lex[allergen]:
            checked_text = remove_exceptions(text, lex[allergen]["exceptions"])
        for term in lex[allergen]["terms"]:
            if contains_phrase(checked_text, term):
                found.add(allergen)
                break
    return found


def tag_recipe(ingredients, lex):
    """Return the allergens present in any segment of any ingredient line."""
    allergens = set()
    for line in ingredients:
        for segment in split_segments(line):
            text, free_of = normalize_line(segment)
            allergens.update(tag_line(text, lex, free_of))
    return allergens
