import argparse
import json
from pathlib import Path

from pyserini.search.lucene import LuceneSearcher

from allergens import contains_phrase, load_lexicon, tag_recipe
from normalize import normalize_line, normalize_pantry

INDEX_DIR = "indexes/recipes"
RECIPES_PATH = Path("data/processed/recipes.jsonl")

# Longer phrases come first so "black pepper" is removed before "pepper".
STAPLES = ["black pepper", "pepper", "salt", "water", "ice"]

DEFAULT_K = 10
DEFAULT_ALPHA = 0.5
DEFAULT_POOL = 200


def load_recipes():
    recipes = {}
    with open(RECIPES_PATH) as f:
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


def filter_allergens(hits, recipes, lexicon, avoid):
    """Keep only hits whose recipe contains none of the allergens in avoid."""
    kept = []
    for docid, score in hits:
        allergens = tag_recipe(recipes[docid]["ingredients"], lexicon)
        has_avoided = False
        for allergen in avoid:
            if allergen in allergens:
                has_avoided = True
                break
        if not has_avoided:
            kept.append((docid, score))
    return kept


def is_staple(text):
    """Return True if a normalized ingredient consists only of staple phrases."""
    padded = " " + text + " "
    for staple in STAPLES:
        target = " " + staple + " "
        while target in padded:
            padded = padded.replace(target, " ")
    return padded.strip() == ""


def matches_pantry(text, pantry_items):
    for item in pantry_items:
        if contains_phrase(text, item) or contains_phrase(item, text):
            return True
    return False


def pantry_coverage(ingredients, pantry_items):
    """Measure how much of a recipe the pantry already covers.

    Returns (coverage, missing), where coverage is the fraction of countable
    ingredient lines matched by some pantry item and missing lists the
    original text of the unmatched lines. Staples (salt, pepper, water, ice)
    and lines that normalize to nothing are not counted. A recipe with no
    countable lines gets a coverage of 0.0 so that degenerate recipes are not
    ranked above real matches.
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


def search(searcher, recipes, lexicon, pantry_text, avoid,
           k=DEFAULT_K, alpha=DEFAULT_ALPHA, pool=DEFAULT_POOL):
    """Retrieve, allergen-filter and re-rank recipes for a pantry.

    Each result's score is alpha * bm25 + (1 - alpha) * coverage, where bm25
    is the raw BM25 score divided by the highest score among the hits that
    survive allergen filtering.
    """
    for allergen in avoid:
        if allergen not in lexicon:
            raise ValueError(f"Unknown allergen: {allergen}")
    if alpha < 0 or alpha > 1:
        raise ValueError(f"alpha must be between 0 and 1, got {alpha}")

    pantry_items = normalize_pantry(pantry_text)
    if not pantry_items:
        return []

    query = " ".join(pantry_items)
    hits = bm25_search(searcher, query, pool)
    kept = filter_allergens(hits, recipes, lexicon, avoid)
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


def main():
    lexicon = load_lexicon()
    parser = argparse.ArgumentParser(
        description="Find recipes that use what is in your pantry and avoid selected allergens."
    )
    parser.add_argument("--pantry", required=True,
                        help="comma-separated list of ingredients you have")
    parser.add_argument("--avoid", nargs="*", default=[], choices=list(lexicon),
                        help="allergens to exclude")
    parser.add_argument("--k", type=int, default=DEFAULT_K,
                        help="number of results to show")
    parser.add_argument("--alpha", type=float, default=DEFAULT_ALPHA,
                        help="weight of BM25 relative to pantry coverage, between 0 and 1")
    parser.add_argument("--pool", type=int, default=DEFAULT_POOL,
                        help="number of BM25 candidates to re-rank")
    args = parser.parse_args()

    if args.alpha < 0 or args.alpha > 1:
        parser.error("--alpha must be between 0 and 1")

    searcher = LuceneSearcher(INDEX_DIR)
    recipes = load_recipes()
    results = search(searcher, recipes, lexicon, args.pantry, args.avoid,
                     k=args.k, alpha=args.alpha, pool=args.pool)
    print_results(results)


if __name__ == "__main__":
    main()
