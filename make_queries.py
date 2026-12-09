"""Build the relevance judgment sheet for the evaluation queries.

For each query in eval/queries.json, the top 10 recipes of the BM25 baseline
and of the full system at every alpha in SWEEP_ALPHAS are pooled. Every pooled
recipe becomes one row of a CSV sheet for an annotator, with the
relevance column left blank. Within a query the rows are shuffled with a seed
derived from the qid, so row order does not reveal which system retrieved a
recipe.

The judging guidelines are RELEVANCE_GUIDELINES below; they are printed after
every run.

Usage:
  python make_queries.py [--queries eval/queries.json] [--output eval/judgments_todo.csv]
"""

import argparse
import csv
import json
import random
from pathlib import Path

from pyserini.search.lucene import LuceneSearcher

from allergens import load_lexicon
from normalize import normalize_pantry
from search import INDEX_DIR, bm25_search, load_recipes, search

BASE_DIR = Path(__file__).resolve().parent
QUERIES_PATH = BASE_DIR / "eval" / "queries.json"
DEFAULT_OUTPUT = BASE_DIR / "eval" / "judgments_todo.csv"

TOP_K = 10
FULL_SYSTEM_ALPHA = 0.5
SWEEP_ALPHAS = (0.0, 0.25, 0.5, 0.75, 1.0)

SHEET_COLUMNS = [
    "qid", "pantry", "avoid", "description", "docid", "title", "ingredients", "relevance",
]
QUERY_FIELDS = ["qid", "pantry", "avoid", "description"]

RELEVANCE_GUIDELINES = """\
Judging guidelines (fill the relevance column with 0, 1 or 2). Judge only from
the pantry, the allergens to avoid and the recipe's ingredients; the full rules
are in eval/rubric.txt.
  2 = a full dish (not a side, sauce, dip, drink or component) with at most
      one main ingredient missing from the pantry, and no ingredient
      containing an avoided allergen. Staples (salt, pepper, water, cooking
      oil, sugar, common dried herbs and spices) never count as missing.
  1 = relevant and free of avoided allergens, but two or more main
      ingredients are missing, or it is a side, sauce, dip, drink or
      component.
  0 = unrelated to the pantry, or any ingredient contains an avoided
      allergen. An allergen violation is always 0."""


class QueryFileError(Exception):
    pass


def load_queries(lexicon, path=QUERIES_PATH):
    """Load the evaluation queries and check that they are well formed.

    Raises QueryFileError listing every problem: missing fields, duplicate
    qids, pantries with no usable ingredient and unknown allergens.
    """
    with open(path, encoding="utf-8") as queries_file:
        queries = json.load(queries_file)
    if not isinstance(queries, list):
        raise QueryFileError(f"{path}: expected a JSON list of queries")

    problems = []
    seen_qids = set()
    for position, query in enumerate(queries, start=1):
        label = f"query {position}"
        if not isinstance(query, dict):
            problems.append(f"{label}: expected an object")
            continue
        missing_fields = []
        for field in QUERY_FIELDS:
            if field not in query:
                missing_fields.append(field)
        if missing_fields:
            problems.append(f"{label}: missing fields: {', '.join(missing_fields)}")
            continue

        qid = query["qid"]
        label = f"query {position} (qid={qid})"
        if qid in seen_qids:
            problems.append(f"{label}: duplicate qid")
        seen_qids.add(qid)
        if not isinstance(query["pantry"], str) or not normalize_pantry(query["pantry"]):
            problems.append(f"{label}: pantry has no usable ingredient")
        if not isinstance(query["avoid"], list):
            problems.append(f"{label}: avoid must be a list of allergen keys")
            continue
        for allergen in query["avoid"]:
            if allergen not in lexicon:
                problems.append(
                    f"{label}: unknown allergen {allergen!r}, expected one of: {', '.join(lexicon)}"
                )

    if problems:
        raise QueryFileError(f"{path}: {len(problems)} problem(s):\n  " + "\n  ".join(problems))
    return queries


def open_searcher():
    return LuceneSearcher(str(INDEX_DIR))


def baseline_ranking(searcher, pantry, k=TOP_K):
    """Rank recipes by plain BM25 on the normalized pantry terms.

    No allergen filtering and no re-ranking are applied.
    """
    query = " ".join(normalize_pantry(pantry))
    if query == "":
        return []
    docids = []
    for docid, _ in bm25_search(searcher, query, k):
        docids.append(docid)
    return docids


def system_ranking(searcher, recipes, lexicon, pantry, avoid, alpha, k=TOP_K):
    docids = []
    for result in search(searcher, recipes, lexicon, pantry, avoid, k=k, alpha=alpha):
        docids.append(result["id"])
    return docids


def sweep_rankings(searcher, recipes, lexicon, query):
    """Return a dict alpha -> full-system ranking for every alpha in SWEEP_ALPHAS."""
    rankings = {}
    for alpha in SWEEP_ALPHAS:
        rankings[alpha] = system_ranking(
            searcher, recipes, lexicon, query["pantry"], query["avoid"], alpha
        )
    return rankings


def pool_documents(qid, baseline_docids, rankings_by_alpha):
    """Return the union of all rankings in a blinded order.

    The union is sorted and then shuffled with the qid as seed, so the order
    is reproducible but independent of which system found each recipe.
    """
    pooled = set(baseline_docids)
    for docids in rankings_by_alpha.values():
        pooled.update(docids)
    ordered = sorted(pooled)
    random.Random(qid).shuffle(ordered)
    return ordered


def build_sheet_rows(queries, searcher, recipes, lexicon):
    rows = []
    for query in queries:
        baseline_docids = baseline_ranking(searcher, query["pantry"])
        rankings_by_alpha = sweep_rankings(searcher, recipes, lexicon, query)
        for docid in pool_documents(query["qid"], baseline_docids, rankings_by_alpha):
            recipe = recipes[docid]
            rows.append({
                "qid": query["qid"],
                "pantry": query["pantry"],
                "avoid": ", ".join(query["avoid"]),
                "description": query["description"],
                "docid": docid,
                "title": recipe["title"],
                "ingredients": " | ".join(recipe["ingredients"]),
                "relevance": "",
            })
    return rows


def write_sheet(rows, path):
    """Write the sheet as UTF-8 with a byte order mark so Excel shows accents correctly."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as sheet_file:
        writer = csv.DictWriter(sheet_file, fieldnames=SHEET_COLUMNS, quoting=csv.QUOTE_MINIMAL)
        writer.writeheader()
        writer.writerows(rows)


def print_summary(queries, rows, path):
    docs_per_query = {}
    for query in queries:
        docs_per_query[query["qid"]] = 0
    for row in rows:
        docs_per_query[row["qid"]] += 1

    counts = list(docs_per_query.values())
    print(f"Wrote {path}")
    print(f"Queries: {len(queries)}")
    print(f"Pooled documents: {len(rows)}")
    if counts:
        print(f"Documents per query: min {min(counts)}, max {max(counts)}, "
              f"mean {len(rows) / len(counts):.1f}")
    for qid, count in docs_per_query.items():
        print(f"  {qid}: {count}")
    print()
    print(RELEVANCE_GUIDELINES)


def main():
    parser = argparse.ArgumentParser(
        description="Pool baseline and full-system results into a blinded relevance judgment sheet."
    )
    parser.add_argument("--queries", type=Path, default=QUERIES_PATH,
                        help="JSON file of evaluation queries")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT,
                        help="CSV file to write the judgment sheet to")
    args = parser.parse_args()

    lexicon = load_lexicon()
    try:
        queries = load_queries(lexicon, args.queries)
    except QueryFileError as error:
        raise SystemExit(str(error)) from None

    recipes = load_recipes()
    searcher = open_searcher()

    rows = build_sheet_rows(queries, searcher, recipes, lexicon)
    write_sheet(rows, args.output)
    print_summary(queries, rows, args.output)


if __name__ == "__main__":
    main()
