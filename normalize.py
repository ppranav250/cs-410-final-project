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

UNICODE_DASHES = str.maketrans("\u2010\u2011\u2012\u2013\u2014\u2015\u2212", "-------")

HALF_AND_HALF_PATTERN = re.compile(
    r"\bhalf[\s-]*(?:and|&|/|['‘’]?n['‘’]?)[\s-]*half\b", re.IGNORECASE
)

NOT_RANGE = r"(?![\s-]*range\b)"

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
]


def fold_to_ascii(text):
    """Replace accented letters with their plain forms and unicode dashes with "-".

    "crème fraîche" becomes "creme fraiche" and "dairy–free" becomes
    "dairy-free". Compatibility characters are decomposed too, so "½" becomes
    "1⁄2", whose fraction slash later normalizes away like any punctuation.
    """
    text = text.translate(UNICODE_DASHES)
    kept = []
    for char in unicodedata.normalize("NFKD", text):
        if not unicodedata.combining(char):
            kept.append(char)
    return "".join(kept)


def standardize(text):
    """Fold text to ASCII and give every spelling of half-and-half one form.

    The single form "half-half" contains no word or symbol that separates
    ingredients, and normalizes to "half half".
    """
    text = fold_to_ascii(text)
    return HALF_AND_HALF_PATTERN.sub("half-half", text)


def find_free_of(text):
    """Remove free-of markers such as "gluten-free" from lowercase text.

    Returns the text with each marker replaced by a space and the set of
    allergens the markers declare absent. "free-range" is not a marker.
    """
    free_of = set()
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
    if word.endswith("ss") or word.endswith("us") or word.endswith("is"):
        return word
    if word.endswith("s") and len(word) > 3:
        return word[:-1]
    return word


def normalize_line(line):
    """Reduce an ingredient line to lowercase singular food words.

    Returns (text, free_of), where free_of is the set of allergens declared
    absent by markers such as "dairy-free" found in the line.
    """
    text = standardize(line).lower()
    text, free_of = find_free_of(text)
    text = re.sub(r"[^a-z ]", " ", text)
    kept = []
    for word in text.split():
        word = singularize(word)
        if word in UNITS or word in PREP_WORDS or word in FILLER_WORDS:
            continue
        kept.append(word)
    return " ".join(kept), free_of


def normalize_pantry(text):
    items = []
    for part in re.split(r"[,;\n]", standardize(text)):
        cleaned, _ = normalize_line(part)
        if cleaned != "":
            items.append(cleaned)
    return items
