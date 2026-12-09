import re
import unicodedata

UNITS = {
    "cup", "c", "tbsp", "tbs", "tbl", "tb", "tablespoon", "tsp", "teaspoon", "t", "oz", "ounce",
    "fluid", "lb", "lbs", "pound", "g", "gram", "kg", "kilogram", "ml", "milliliter", "millilitre",
    "l", "liter", "litre", "quart", "qt", "pint", "pt", "gallon", "gal", "pkg", "pk", "package",
    "packet", "pkt", "pouch", "can", "tin", "jar", "bottle", "box", "carton", "container", "stick",
    "clove", "slice", "dash", "pinch", "handful", "bunch", "head", "sprig", "piece", "envelope",
    "bag", "dozen", "doz", "inch", "cm", "mm", "sm", "med", "lg",
}

PREP_WORDS = {
    "chopped", "diced", "minced", "sliced", "melted", "softened", "beaten", "grated", "shredded",
    "crushed", "cubed", "peeled", "seeded", "drained", "rinsed", "cooked", "uncooked", "fresh",
    "freshly", "frozen", "large", "small", "medium", "finely", "coarsely", "thinly", "roughly",
    "loosely", "packed", "firmly", "lightly", "heaping", "level", "cut", "thick", "thin", "fine",
    "extra", "halved", "quartered", "trimmed", "unsalted", "salted", "warm", "cold", "room",
    "temperature", "boneless", "skinless", "boned", "skinned", "deveined", "shelled", "unshelled",
    "unpeeled", "undrained", "undiluted", "pitted", "cored", "stemmed", "scrubbed", "washed",
    "cleaned", "juiced", "squeezed", "julienned", "thawed", "cooled", "chilled", "warmed",
    "soaked", "broken", "torn", "smashed", "pressed", "picked", "sifted", "removed", "separated",
    "lengthwise", "crosswise", "chunk", "cube", "strip", "wedge", "dice",
}

FILLER_WORDS = {
    "a", "an", "the", "and", "or", "of", "to", "into", "in", "with", "for", "plus", "more",
    "about", "approximately", "optional", "taste", "serving", "accompaniment", "garnish",
    "divided", "reserved", "reserve", "weight", "dusting", "greasing", "brand", "store", "bought",
    "use", "using", "used", "as", "such", "like", "if", "desired", "needed", "enough", "each",
    "any", "other", "some", "per", "total", "etc", "very", "slightly", "well", "only", "just",
    "also", "too", "not", "no", "see", "note", "recipe", "page", "preferably", "prefer",
    "recommended", "choice", "favorite", "kind", "good", "best", "possibly", "depending", "make",
    "add", "work", "serve", "follow", "drain", "thru", "through", "until", "minute", "then",
    "from", "by", "at", "on", "up", "out", "off", "over", "i", "you", "your", "it", "is", "be",
    "are", "do", "may", "will", "have", "this", "that", "them", "but", "one", "two", "three",
    "s", "r", "x",
}

UNICODE_REPLACEMENTS = str.maketrans({
    "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-", "\u2014": "-", "\u2015": "-",
    "\u2212": "-", "\u2122": " ", "\u2120": " ", "\u00ae": " ", "\u00a9": " ",
})

CONJUNCTION = r"[\s-]*(?:and|&|/|['‘’]?[\s-]*n[\s-]*['‘’]?)[\s-]*"

# Product names that contain a word or symbol separating ingredients get one
# form without it, so that splitting a line into phrases keeps them whole.
CANONICAL_PHRASES = [
    (re.compile(r"\bhalf" + CONJUNCTION + r"half\b", re.IGNORECASE), "half-half"),
    (re.compile(r"\bbread" + CONJUNCTION + r"butter(?=[\s-]*pickl)", re.IGNORECASE),
     "bread-butter"),
    (re.compile(r"\bshake" + CONJUNCTION + r"bake\b", re.IGNORECASE), "shake-bake"),
    (re.compile(r"\bblack[\s-]+beans?[\s-]*(?:and|&)[\s-]*garlic[\s-]+sauce\b", re.IGNORECASE),
     "black bean garlic sauce"),
]

PHRASE_SEPARATORS = re.compile(r"[,;/()\[\]&\n]|\b(?:or|and|plus|with)\b", re.IGNORECASE)

NOT_RANGE = r"(?![\s-]*ranges?\b)"

NEGATION = r"\b(?:no|without)[\s-]+"

FREE_OF_MARKERS = [
    (re.compile(r"\bnon[\s-]*dairy\b"), "dairy"),
    (re.compile(r"\b(?:dairy|milk)[\s-]*free\b" + NOT_RANGE), "dairy"),
    (re.compile(r"\begg[\s-]*free\b" + NOT_RANGE), "egg"),
    (re.compile(r"\begg[\s-]*replacers?\b"), "egg"),
    (re.compile(r"\b(?:gluten|wheat)[\s-]*free\b" + NOT_RANGE), "wheat"),
    (re.compile(r"\bpeanut[\s-]*free\b" + NOT_RANGE), "peanut"),
    (re.compile(r"\bnut[\s-]*free\b" + NOT_RANGE), "tree_nut"),
    (re.compile(r"\bsoy[\s-]*free\b" + NOT_RANGE), "soy"),
    (re.compile(r"\bsesame[\s-]*free\b" + NOT_RANGE), "sesame"),
    (re.compile(NEGATION + r"(?:dairy|milk|cheese|butter)\b"), "dairy"),
    (re.compile(NEGATION + r"eggs?\b"), "egg"),
    (re.compile(NEGATION + r"(?:flour|wheat|gluten)\b"), "wheat"),
    (re.compile(NEGATION + r"peanuts?\b"), "peanut"),
    (re.compile(NEGATION + r"nuts?\b"), "tree_nut"),
    (re.compile(NEGATION + r"soy\b"), "soy"),
    (re.compile(NEGATION + r"sesame\b"), "sesame"),
    (re.compile(NEGATION + r"fish\b"), "fish"),
    (re.compile(NEGATION + r"shellfish\b"), "shellfish"),
    (re.compile(r"\b(?:dairy|milk|cheese|butter)less\b"), "dairy"),
    (re.compile(r"\beggless\b"), "egg"),
    (re.compile(r"\bflourless\b"), "wheat"),
    (re.compile(r"\bnutless\b"), "tree_nut"),
]

ANY_FREE_OF_MARKER = re.compile("|".join(pattern.pattern for pattern, _ in FREE_OF_MARKERS))

NON_LETTERS = re.compile(r"[^a-z ]")


def fold_to_ascii(text):
    """Replace accented letters with their plain forms and unicode dashes with "-".

    "crème fraîche" becomes "creme fraiche" and "dairy–free" becomes
    "dairy-free". Compatibility characters are decomposed too, so "½" becomes
    "1⁄2", whose fraction slash later normalizes away like any punctuation.
    Trademark and copyright signs become spaces, so "Bisquick™" does not
    turn into "BisquickTM".
    """
    if text.isascii():
        return text
    text = text.translate(UNICODE_REPLACEMENTS)
    kept = []
    for char in unicodedata.normalize("NFKD", text):
        if not unicodedata.combining(char):
            kept.append(char)
    return "".join(kept)


def standardize(text):
    """Fold text to ASCII and give multi-word product names one form each.

    Every spelling of half-and-half becomes "half-half", and likewise for
    bread-and-butter pickles, Shake 'n Bake and black bean and garlic sauce.
    The resulting forms contain no word or symbol that split_phrases splits
    on. Standardizing standardized text changes nothing.
    """
    text = fold_to_ascii(text)
    for pattern, replacement in CANONICAL_PHRASES:
        text = pattern.sub(replacement, text)
    return text


def split_phrases(text):
    """Split standardized text into the phrases that name separate ingredients.

    Text is split on commas, semicolons, slashes, parentheses, brackets,
    newlines, "&" and the words "or", "and", "plus" and "with". Phrases that
    contain only whitespace are dropped.
    """
    phrases = []
    for phrase in PHRASE_SEPARATORS.split(text):
        if phrase.strip() != "":
            phrases.append(phrase)
    return phrases


def find_free_of(text):
    """Remove free-of markers such as "gluten-free" from lowercase text.

    Markers are "X-free", "non-dairy", "egg replacer", negations such as "no
    eggs" or "without butter", and words such as "eggless" or "flourless".
    Returns the text with each marker replaced by a space and the set of
    allergens the markers declare absent. "free-range" is not a marker.
    """
    free_of = set()
    if not ANY_FREE_OF_MARKER.search(text):
        return text, free_of
    for pattern, allergen in FREE_OF_MARKERS:
        if pattern.search(text):
            free_of.add(allergen)
            text = pattern.sub(" ", text)
    return text, free_of


def singularize(word):
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith("oes") or word.endswith("xes"):
        return word[:-2]
    if word.endswith("ches") or word.endswith("shes"):
        return word[:-2]
    if word.endswith("ss") or word.endswith("us"):
        return word
    if word.endswith("is") and len(word) <= 4:
        return word
    if word.endswith("s") and len(word) > 3:
        return word[:-1]
    return word


def normalize_standardized(text):
    """Normalize text that standardize has already processed.

    Returns the same (text, free_of) pair as normalize_line.
    """
    text, free_of = find_free_of(text.lower())
    text = NON_LETTERS.sub(" ", text)
    kept = []
    for word in text.split():
        word = singularize(word)
        if word in UNITS or word in PREP_WORDS or word in FILLER_WORDS:
            continue
        kept.append(word)
    return " ".join(kept), free_of


def normalize_line(line):
    """Reduce an ingredient line to lowercase singular food words.

    Returns (text, free_of), where free_of is the set of allergens declared
    absent by markers such as "dairy-free" found in the line.
    """
    return normalize_standardized(standardize(line))


def normalize_pantry(text):
    """Split pantry text into normalized items.

    Items are separated like the phrases of an ingredient line, so "milk and
    eggs" gives two items while "half and half" stays one.
    """
    items = []
    for phrase in split_phrases(standardize(text)):
        cleaned, _ = normalize_standardized(phrase)
        if cleaned != "":
            items.append(cleaned)
    return items
