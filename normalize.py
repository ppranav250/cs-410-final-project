import re

UNITS = {
    "cup", "cups", "c", "tbsp", "tbs", "tbl", "tb", "tablespoon", "tablespoons", "tsp", "teaspoon",
    "teaspoons", "t", "oz", "ounce", "ounces", "lb", "lbs", "pound", "pounds", "g", "gram", "grams",
    "kg", "kilogram", "ml", "milliliter", "millilitre", "l", "liter", "litre", "quart", "qt",
    "pint", "pt", "gallon", "gal", "pkg", "pk", "package", "packet", "pkt", "pouch", "can", "cans",
    "tin", "jar", "bottle", "box", "carton", "container", "stick", "sticks", "clove", "cloves",
    "slice", "slices", "dash", "pinch", "handful", "bunch", "head", "sprig", "sprigs", "piece",
    "pieces", "envelope", "bag", "dozen", "doz", "inch", "cm", "mm", "sm", "med", "lg",
}

PREP_WORDS = {
    "chopped", "diced", "minced", "sliced", "melted", "softened", "beaten", "divided", "grated",
    "shredded", "crushed", "cubed", "peeled", "seeded", "drained", "rinsed", "cooked", "uncooked",
    "fresh", "freshly", "frozen", "large", "small", "medium", "finely", "coarsely", "thinly",
    "roughly", "optional", "taste", "room", "temperature", "about", "approximately", "plus", "more",
    "for", "serving", "packed", "firmly", "lightly", "heaping", "level", "and", "or", "of", "the",
    "to", "into", "cut", "thick", "halved", "quartered", "trimmed", "unsalted", "salted", "warm",
    "cold", "accompaniment", "garnish", "a", "an", "in", "with",
}

DESCRIPTOR_WORDS = {
    "boneless", "skinless", "boned", "skinned", "deveined", "shelled", "unshelled", "unpeeled",
    "undrained", "undiluted", "pitted", "cored", "stemmed", "scrubbed", "washed", "cleaned",
    "juiced", "squeezed", "julienned", "thawed", "cooled", "chilled", "warmed", "soaked",
    "broken", "torn", "smashed", "pressed", "picked", "sifted", "removed", "separated",
    "reserved", "reserve", "weight", "fluid", "loosely", "extra", "thin", "fine", "lengthwise",
    "crosswise", "chunk", "cube", "strip", "wedge", "dice", "dusting", "greasing", "brand",
    "store", "bought",
    "use", "using", "used", "as", "such", "like", "if", "desired", "needed", "enough", "each",
    "any", "other", "some", "per", "total", "etc", "very", "slightly", "well", "only", "just",
    "also", "too", "not", "no", "see", "note", "recipe", "page", "preferably", "prefer",
    "recommended", "choice", "favorite", "kind", "good", "best", "possibly", "depending", "make",
    "add", "work", "serve", "follow", "drain", "thru", "through", "until", "minute", "then",
    "from", "by", "at", "on", "up", "out", "off", "over", "i", "you", "your", "it", "is", "be",
    "are", "do", "may", "will", "have", "this", "that", "them", "but", "one", "two", "three",
    "s", "r", "x",
}

FREE_OF_MARKERS = [
    (re.compile(r"\bnon[\s-]*dairy\b"), "dairy"),
    (re.compile(r"\b(?:dairy|milk)[\s-]*free\b"), "dairy"),
    (re.compile(r"\begg[\s-]*free\b"), "egg"),
    (re.compile(r"\begg[\s-]*replacers?\b"), "egg"),
    (re.compile(r"\b(?:gluten|wheat)[\s-]*free\b"), "wheat"),
    (re.compile(r"\bpeanut[\s-]*free\b"), "peanut"),
    (re.compile(r"\bnut[\s-]*free\b"), "tree_nut"),
    (re.compile(r"\bsoy[\s-]*free\b"), "soy"),
    (re.compile(r"\bsesame[\s-]*free\b"), "sesame"),
]


def find_free_of(text):
    """Remove free-of markers such as "gluten-free" from lowercase text.

    Returns the text with each marker replaced by a space and the set of
    allergens the markers declare absent.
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
    text = line.lower()
    text, free_of = find_free_of(text)
    text = re.sub(r"[^a-z ]", " ", text)
    kept = []
    for word in text.split():
        word = singularize(word)
        if word in UNITS or word in PREP_WORDS or word in DESCRIPTOR_WORDS:
            continue
        kept.append(word)
    return " ".join(kept), free_of


def normalize_pantry(text):
    items = []
    for part in re.split(r"[,;\n]", text):
        cleaned, _ = normalize_line(part)
        if cleaned != "":
            items.append(cleaned)
    return items
