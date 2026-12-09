import json
import re
from pathlib import Path

from normalize import normalize_line, standardize

LEXICON_PATH = Path(__file__).resolve().parent / "allergen_lexicon.json"

SEGMENT_SPLIT_PATTERN = re.compile(
    r"[,;/()\[\]&]|\b(?:or|and|plus|with)\b", re.IGNORECASE
)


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
    """Split an ingredient line into the parts that name separate ingredients.

    Lines are split on commas, semicolons, slashes, parentheses, brackets, "&"
    and the words "or", "and", "plus" and "with". Each segment is tagged on
    its own, so a free-of marker applies only to its segment and words from
    different ingredients never join into one phrase: "coconut plus milk"
    does not read as "coconut milk". Every spelling of half-and-half is
    standardized first so that it stays one segment.
    """
    segments = []
    for segment in SEGMENT_SPLIT_PATTERN.split(standardize(line)):
        if segment.strip() != "":
            segments.append(segment)
    return segments


def tag_line(text, lexicon, free_of):
    found = set()
    for allergen in lexicon:
        if allergen in free_of:
            continue
        checked_text = text
        if "exceptions" in lexicon[allergen]:
            checked_text = remove_exceptions(text, lexicon[allergen]["exceptions"])
        for term in lexicon[allergen]["terms"]:
            if contains_phrase(checked_text, term):
                found.add(allergen)
                break
    return found


def tag_recipe(ingredients, lexicon):
    """Return the allergens present in any segment of any ingredient line."""
    allergens = set()
    for line in ingredients:
        for segment in split_segments(line):
            text, free_of = normalize_line(segment)
            allergens.update(tag_line(text, lexicon, free_of))
    return allergens


def recipe_allergens(recipe, lexicon):
    """Return the allergens in a recipe's ingredients or named in its title.

    Some recipes name an allergen only in the title, as in "Lemon Shrimp And
    Rice" with no shrimp line, so the title is tagged like one more line.
    """
    allergens = tag_recipe(recipe["ingredients"], lexicon)
    allergens.update(tag_recipe([recipe["title"]], lexicon))
    return allergens
