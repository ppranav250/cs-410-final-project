import argparse
import json
import numbers
from pathlib import Path

from pyserini.search.lucene import LuceneSearcher

from allergens import contains_phrase, load_lexicon, recipe_allergens
from normalize import normalize_line, normalize_pantry

BASE_DIR = Path(__file__).resolve().parent
INDEX_DIR = BASE_DIR / "indexes" / "recipes"
RECIPES_PATH = BASE_DIR / "data" / "processed" / "recipes.jsonl"

# Each staple maps to the words that may describe it without making it a
# different ingredient, so "kosher salt" is a staple but "hot pepper" is not.
# Longer phrases come first so "black pepper" is removed before "pepper".
STAPLE_MODIFIERS = {
    "black pepper": {"ground", "cracked", "coarse"},
    "pepper": {"ground", "cracked", "coarse"},
    "salt": {"kosher", "sea", "coarse", "table", "ground"},
    "water": {"boiling", "hot"},
    "ice": {"cracked"},
}

DEFAULT_K = 10
DEFAULT_ALPHA = 0.5
DEFAULT_POOL = 200
MAX_POOL = 6400


def load_recipes():
    recipes = {}
    with open(RECIPES_PATH, encoding="utf-8") as f:
        for line in f:
            record = json.loads(line)
            recipes[record["id"]] = record
    return recipes


def bm25_search(searcher, query, k):
    hits = searcher.search(query, k=k)
    results = []
    for hit in hits:
        results.append((hit.docid, hit.score))
    return results


def filter_allergens(hits, recipes, lexicon, avoid, allergen_cache=None):
    """Keep only hits whose recipe contains none of the allergens in avoid.

    A recipe contains an allergen if its ingredients or its title name it.

    allergen_cache, if given, maps docid to the recipe's allergen set; it is
    read before tagging a recipe and filled with every recipe tagged here.
    """
    if not avoid:
        return list(hits)
    if allergen_cache is None:
        allergen_cache = {}

    kept = []
    for docid, score in hits:
        if docid not in allergen_cache:
            allergen_cache[docid] = recipe_allergens(recipes[docid], lexicon)
        allergens = allergen_cache[docid]
        has_avoided = False
        for allergen in avoid:
            if allergen in allergens:
                has_avoided = True
                break
        if not has_avoided:
            kept.append((docid, score))
    return kept


def retrieve_allowed(searcher, recipes, lexicon, query, avoid, k, pool):
    """Return BM25 hits that pass the allergen filter, in BM25 order.

    Starts with pool candidates and doubles the pool while fewer than k
    candidates survive, stopping once the index has no more matches or the
    pool reaches MAX_POOL.
    """
    allergen_cache = {}
    size = pool
    while True:
        hits = bm25_search(searcher, query, size)
        kept = filter_allergens(hits, recipes, lexicon, avoid, allergen_cache)
        index_exhausted = len(hits) < size
        if len(kept) >= k or index_exhausted or size >= MAX_POOL:
            return kept
        size = min(size * 2, MAX_POOL)


def is_staple(text):
    """Return True if a normalized ingredient consists only of staples.

    Words left after removing the staple phrases are allowed only if they
    are modifiers of a staple found in the same text.
    """
    padded = " " + text + " "
    allowed_modifiers = set()
    for staple, modifiers in STAPLE_MODIFIERS.items():
        target = " " + staple + " "
        if target not in padded:
            continue
        while target in padded:
            padded = padded.replace(target, " ")
        allowed_modifiers.update(modifiers)

    for word in padded.split():
        if word not in allowed_modifiers:
            return False
    return True


def matches_pantry(text, pantry_items):
    for item in pantry_items:
        if contains_phrase(text, item):
            return True
    return False


def pantry_coverage(ingredients, pantry_items):
    """Measure how much of a recipe the pantry already covers.

    pantry_items must already be normalized, as returned by normalize_pantry.

    Returns (coverage, missing), where coverage is the fraction of countable
    ingredient lines covered by the pantry and missing lists the original
    text of the uncovered lines. A line is covered when some pantry item
    appears in it as a whole-word phrase, so "butter" covers "1 cup unsalted
    butter" but "peanut butter" does not cover "1 cup butter", and "egg
    noodle" does not cover "2 eggs". Staples (salt, pepper, water, ice and
    common variants such as kosher salt or boiling water) and lines that
    normalize to nothing are not counted. A recipe with no countable lines
    gets a coverage of 0.0 so that degenerate recipes are not ranked above
    real matches.
    """
    countable = 0
    matched = 0
    missing = []
    for line in ingredients:
        text, _ = normalize_line(line)
        if text == "" or is_staple(text):
            continue
        countable += 1
        if matches_pantry(text, pantry_items):
            matched += 1
        else:
            missing.append(line)
    if countable == 0:
        return 0.0, missing
    return matched / countable, missing


def require_int(name, value):
    if isinstance(value, bool) or not isinstance(value, numbers.Integral):
        raise TypeError(f"{name} must be an integer, got {value!r}")


def validate_search_args(lexicon, avoid, k, alpha, pool):
    if not isinstance(avoid, (list, tuple, set, frozenset)):
        raise TypeError(
            f"avoid must be a list, tuple or set of allergen names, got {avoid!r}"
        )
    for allergen in avoid:
        if not isinstance(allergen, str):
            raise TypeError(f"avoid must contain allergen names as strings, got {allergen!r}")
        if allergen not in lexicon:
            raise ValueError(
                f"unknown allergen {allergen!r}, expected one of: {', '.join(lexicon)}"
            )
    require_int("k", k)
    if k < 1:
        raise ValueError(f"k must be at least 1, got {k}")
    require_int("pool", pool)
    if not 1 <= pool <= MAX_POOL:
        raise ValueError(f"pool must be between 1 and {MAX_POOL}, got {pool}")
    if isinstance(alpha, bool) or not isinstance(alpha, numbers.Real):
        raise TypeError(f"alpha must be a number, got {alpha!r}")
    if not 0 <= alpha <= 1:
        raise ValueError(f"alpha must be between 0 and 1, got {alpha}")


def search(searcher, recipes, lexicon, pantry_text, avoid,
           k=DEFAULT_K, alpha=DEFAULT_ALPHA, pool=DEFAULT_POOL):
    """Retrieve, allergen-filter and re-rank recipes for a pantry.

    pool is the initial number of BM25 candidates and may not exceed
    MAX_POOL; the pool doubles, up to MAX_POOL, while fewer than k candidates
    survive allergen filtering. Each result's score is
    alpha * bm25 + (1 - alpha) * coverage, where bm25 is the raw BM25 score
    divided by the highest score among the surviving candidates.
    """
    validate_search_args(lexicon, avoid, k, alpha, pool)
    k = int(k)
    pool = int(pool)
    alpha = float(alpha)

    pantry_items = normalize_pantry(pantry_text)
    if not pantry_items:
        return []

    query = " ".join(pantry_items)
    kept = retrieve_allowed(searcher, recipes, lexicon, query, avoid, k, pool)
    if not kept:
        return []

    max_score = 0.0
    for _, raw_score in kept:
        max_score = max(max_score, raw_score)

    results = []
    for docid, raw_score in kept:
        recipe = recipes[docid]
        coverage, missing = pantry_coverage(recipe["ingredients"], pantry_items)
        bm25 = raw_score / max_score
        results.append({
            "id": docid,
            "title": recipe["title"],
            "score": alpha * bm25 + (1 - alpha) * coverage,
            "bm25": bm25,
            "coverage": coverage,
            "missing": missing,
        })

    results.sort(key=lambda result: (result["score"], result["bm25"]), reverse=True)
    return results[:k]


def print_results(results):
    if not results:
        print("No recipes found.")
        return
    for rank, result in enumerate(results, start=1):
        print(f"{rank:>2}. {result['title']}")
        print(f"    score={result['score']:.3f}  bm25={result['bm25']:.3f}  "
              f"coverage={result['coverage']:.3f}")
        if result["missing"]:
            print("    missing: " + "; ".join(result["missing"]))
        else:
            print("    missing: none")


def positive_int(value):
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"expected a positive integer, got {value!r}"
        ) from None
    if number < 1:
        raise argparse.ArgumentTypeError(f"expected a positive integer, got {value!r}")
    return number


def pool_size(value):
    number = positive_int(value)
    if number > MAX_POOL:
        raise argparse.ArgumentTypeError(f"expected at most {MAX_POOL}, got {value!r}")
    return number


def unit_weight(value):
    try:
        number = float(value)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"expected a number between 0 and 1, got {value!r}"
        ) from None
    if not 0 <= number <= 1:
        raise argparse.ArgumentTypeError(f"expected a number between 0 and 1, got {value!r}")
    return number


def main():
    lexicon = load_lexicon()
    parser = argparse.ArgumentParser(
        description="Find recipes that use what is in your pantry and avoid selected allergens."
    )
    parser.add_argument("--pantry", required=True,
                        help="comma-separated list of ingredients you have")
    parser.add_argument("--avoid", nargs="*", default=[], choices=list(lexicon),
                        help="allergens to exclude")
    parser.add_argument("--k", type=positive_int, default=DEFAULT_K,
                        help="number of results to show")
    parser.add_argument("--alpha", type=unit_weight, default=DEFAULT_ALPHA,
                        help="weight of BM25 relative to pantry coverage, between 0 and 1")
    parser.add_argument("--pool", type=pool_size, default=DEFAULT_POOL,
                        help=f"initial number of BM25 candidates to re-rank, at most {MAX_POOL}")
    args = parser.parse_args()

    searcher = LuceneSearcher(str(INDEX_DIR))
    recipes = load_recipes()
    results = search(searcher, recipes, lexicon, args.pantry, args.avoid,
                     k=args.k, alpha=args.alpha, pool=args.pool)
    print_results(results)


if __name__ == "__main__":
    main()
