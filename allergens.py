import json
from pathlib import Path

from normalize import normalize_standardized, split_phrases, standardize

LEXICON_PATH = Path(__file__).resolve().parent / "allergen_lexicon.json"

MAX_COMPILED_LEXICONS = 8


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


def word_ngrams(words, longest):
    """Yield every run of up to longest consecutive words, joined by spaces."""
    for start in range(len(words)):
        end = min(start + longest, len(words))
        for stop in range(start + 1, end + 1):
            yield " ".join(words[start:stop])


class CompiledLexicon:
    """Lookup tables that let a lexicon be matched without scanning every phrase.

    Terms are found by looking up each run of consecutive words of a line, and
    only exceptions whose words all occur in the line are tried, in lexicon
    order. Matching this way gives the same result as checking every term and
    exception of the lexicon in turn.
    """

    def __init__(self, lexicon):
        self.allergens = list(lexicon)
        self.terms = {}
        self.longest_term = {}
        self.allergens_by_term = {}
        self.exceptions_by_word = {}
        for allergen in self.allergens:
            entry = lexicon[allergen]
            self.terms[allergen] = set(entry["terms"])
            self.longest_term[allergen] = 0
            for term in entry["terms"]:
                self.longest_term[allergen] = max(self.longest_term[allergen], len(term.split()))
                self.allergens_by_term.setdefault(term, set()).add(allergen)
            for position, exception in enumerate(entry.get("exceptions", [])):
                exception_words = exception.split()
                candidate = (allergen, position, exception, frozenset(exception_words))
                self.exceptions_by_word.setdefault(exception_words[0], []).append(candidate)
        self.longest_any_term = max(self.longest_term.values(), default=0)

    def exceptions_in(self, words):
        """Return, per allergen, the exceptions whose words all occur in words.

        Each allergen's exceptions keep their lexicon order.
        """
        present = set(words)
        found = {}
        for word in present:
            candidates = self.exceptions_by_word.get(word, ())
            for allergen, position, exception, exception_words in candidates:
                if exception_words <= present:
                    found.setdefault(allergen, []).append((position, exception))
        ordered = {}
        for allergen, exceptions in found.items():
            exceptions.sort()
            ordered[allergen] = [exception for _, exception in exceptions]
        return ordered

    def allergens_named(self, words):
        """Return the allergens with a term among the word runs of words."""
        named = set()
        for ngram in word_ngrams(words, self.longest_any_term):
            allergens = self.allergens_by_term.get(ngram)
            if allergens is not None:
                named.update(allergens)
        return named

    def names_allergen(self, words, allergen):
        terms = self.terms[allergen]
        for ngram in word_ngrams(words, self.longest_term[allergen]):
            if ngram in terms:
                return True
        return False


_compiled_lexicons = {}


def compile_lexicon(lexicon):
    """Return the CompiledLexicon for lexicon, building it on first use.

    The result is reused for as long as the same lexicon object is passed, so
    a lexicon must not be modified once it has been used for tagging.
    """
    cached = _compiled_lexicons.get(id(lexicon))
    if cached is not None and cached[0] is lexicon:
        return cached[1]
    if len(_compiled_lexicons) >= MAX_COMPILED_LEXICONS:
        _compiled_lexicons.clear()
    compiled = CompiledLexicon(lexicon)
    _compiled_lexicons[id(lexicon)] = (lexicon, compiled)
    return compiled


def split_segments(line):
    """Split an ingredient line into the parts that name separate ingredients.

    The line is standardized and split by split_phrases. Each segment is
    tagged on its own, so a free-of marker applies only to its segment and
    words from different ingredients never join into one phrase: "coconut
    plus milk" does not read as "coconut milk". Segments are returned
    standardized.
    """
    return split_phrases(standardize(line))


def tag_line(text, lexicon, free_of):
    """Return the allergens named in normalized text.

    An allergen is named when one of its terms appears as whole words after
    its exceptions are removed. Allergens in free_of are never returned.
    """
    compiled = compile_lexicon(lexicon)
    words = text.split()
    exceptions = compiled.exceptions_in(words)
    named = compiled.allergens_named(words)
    found = set()
    for allergen in compiled.allergens:
        if allergen in free_of:
            continue
        if allergen in exceptions:
            checked_words = remove_exceptions(text, exceptions[allergen]).split()
            if compiled.names_allergen(checked_words, allergen):
                found.add(allergen)
        elif allergen in named:
            found.add(allergen)
    return found


def tag_recipe(ingredients, lexicon):
    """Return the allergens present in any segment of any ingredient line."""
    allergens = set()
    for line in ingredients:
        for segment in split_segments(line):
            text, free_of = normalize_standardized(segment)
            allergens.update(tag_line(text, lexicon, free_of))
    return allergens


def tag_title(title, lexicon):
    """Return the allergens named in a recipe title.

    A free-of marker anywhere in the title, such as "Gluten-Free" or "(No
    Eggs)", covers the whole title. Terms are still matched within the
    segments of split_segments, so "Carrot Cake with Cream Cheese Frosting"
    does not read as the exception "cake cream cheese" and "Oyster and
    Mushroom Chowder" does not read as "oyster mushroom".
    """
    texts = []
    free_of = set()
    for segment in split_segments(title):
        text, segment_free_of = normalize_standardized(segment)
        texts.append(text)
        free_of.update(segment_free_of)
    allergens = set()
    for text in texts:
        allergens.update(tag_line(text, lexicon, free_of))
    return allergens


def recipe_allergens(recipe, lexicon):
    """Return the allergens in a recipe's ingredients or named in its title.

    Some recipes name an allergen only in the title, as in "Lemon Shrimp And
    Rice" with no shrimp line.
    """
    allergens = tag_recipe(recipe["ingredients"], lexicon)
    allergens.update(tag_title(recipe["title"], lexicon))
    return allergens
