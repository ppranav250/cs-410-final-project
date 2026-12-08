import re

units = {"cup", "cups", "c", "tbsp", "tablespoon", "tablespoons", "tsp", "teaspoon", "teaspoons", "t", "oz", "ounce", "ounces", "lb", "lbs", "pound", "pounds", "g", "gram", "grams", "kg", "ml", "liter", "quart", "qt", "pint", "pt", "gallon", "gal", "pkg", "package", "can", "cans", "jar", "bottle", "box", "carton", "container", "stick", "sticks", "clove", "cloves", "slice", "slices", "dash", "pinch", "bunch", "head", "sprig", "sprigs", "piece", "pieces", "envelope", "bag", "inch",}

prepwords = {"chopped", "diced", "minced", "sliced", "melted", "softened", "beaten", "divided", "grated", "shredded", "crushed", "cubed", "peeled", "seeded", "drained", "rinsed", "cooked", "uncooked", "fresh", "freshly", "frozen", "large", "small", "medium", "finely", "coarsely", "thinly", "roughly", "optional", "taste", "room", "temperature", "about", "approximately", "plus", "more", "for", "serving", "packed", "firmly", "lightly", "heaping", "level", "and", "or", "of", "the", "to", "into", "cut", "thick", "halved", "quartered", "trimmed", "unsalted", "salted", "warm", "cold", "accompaniment", "garnish", "a", "an", "in", "with",}


freewords = {"dairy": "dairy", "milk": "dairy", "lactose": "dairy", "egg": "egg", "gluten": "wheat", "wheat": "wheat", "peanut": "peanut", "nut": "tree_nut", "soy": "soy", "sesame": "sesame",}

subphrases = {"non-dairy": "dairy", "nondairy": "dairy", "non dairy": "dairy", "egg substitute": "egg", "egg replacer": "egg",}


def find_free_of(txt):
    freeof = set()
    for w in freewords:
        phr1 = w + "-free"
        phr2 = w + " free"
        if phr1 in txt or phr2 in txt:
            freeof.add(freewords[w])
            txt = txt.replace(phr1, " ")
            txt = txt.replace(phr2, " ")
    for phr in subphrases:
        if phr in txt:
            freeof.add(subphrases[phr])
            txt = txt.replace(phr, " ")
    return txt, freeof

def singularize(w):
    if w.endswith("ies") and len(w) > 4:
        return w[:-3]+ "y"
    if w.endswith("oes") or w.endswith("xes"):
        return w[:-2]
    if w.endswith("ches") or w.endswith("shes"):
        return w[:-2]
    if w.endswith("ss") or w.endswith("us") or w.endswith("is"):
        return w
    if w.endswith("s") and len(w) > 3:
        return w[:-1]
    return w


def normalize_line(line):
    txt = line.lower()
    txt, free_of = find_free_of(txt)
    txt=re.sub(r"\(.*?\)", " ", txt)
    txt = txt.split(",")[0]
    txt=re.sub(r"[^a-z ]", " ", txt)
    keep=[]
    for w in txt.split():
        w=singularize(w)
        if w in units or w in prepwords:
            continue
        keep.append(w)
    return " ".join(keep), free_of

def normalize_pantry(txt):
    items = []
    for part in txt.split(","):
        cleaned, free_of = normalize_line(part)
        if cleaned != "":
            items.append(cleaned)
    return items