import importlib.util
import math
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

from normalize import normalize_pantry

SEARCH_PATH = Path(__file__).resolve().parent.parent / "search.py"


def load_search_without_pyserini():
    """Load search.py with pyserini stubbed out, so no JVM is started.

    The module is not registered in sys.modules, so it never stands in for the
    real search module elsewhere.
    """
    lucene = ModuleType("pyserini.search.lucene")
    lucene.LuceneSearcher = None
    stubs = {
        "pyserini": ModuleType("pyserini"),
        "pyserini.search": ModuleType("pyserini.search"),
        "pyserini.search.lucene": lucene,
    }
    with pytest.MonkeyPatch.context() as patch:
        for name, module in stubs.items():
            patch.setitem(sys.modules, name, module)
        spec = importlib.util.spec_from_file_location("search", SEARCH_PATH)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


search = load_search_without_pyserini()


class FakeSearcher:
    """Return a fixed ranking of (docid, score) pairs, truncated to k."""

    def __init__(self, ranking):
        self.ranking = ranking
        self.requested_sizes = []

    def search(self, query, k):
        self.requested_sizes.append(k)
        return [SimpleNamespace(docid=docid, score=score) for docid, score in self.ranking[:k]]


RECIPES = {
    "omelet": {"title": "Cheese Omelet",
               "ingredients": ["3 eggs", "1/4 cup cheddar cheese", "salt and pepper to taste"]},
    "salad": {"title": "Chicken Salad",
              "ingredients": ["2 cups cooked chicken", "1/2 cup mayonnaise", "1 stalk celery"]},
    "stir_fry": {"title": "Chicken Stir Fry",
                 "ingredients": ["1 lb chicken breast", "2 tbsp soy sauce", "1 cup broccoli"]},
    "rice": {"title": "Chicken Thighs",
             "ingredients": ["1 lb chicken thighs", "1 cup rice", "2 cups water"]},
}


def coverage(ingredients, pantry_text):
    return search.pantry_coverage(ingredients, normalize_pantry(pantry_text))


@pytest.mark.parametrize(
    ("line", "pantry_text", "covered"),
    [
        pytest.param("2 boneless skinless chicken breasts", "chicken", True,
                     id="chicken-covers-chicken-breasts"),
        pytest.param("1 cup unsalted butter", "butter", True, id="butter-covers-unsalted-butter"),
        pytest.param("1 cup butter", "peanut butter", False, id="peanut-butter-not-butter"),
        pytest.param("1 can chickpeas", "pea", False, id="pea-not-chickpeas"),
        pytest.param("1 eggplant", "egg", False, id="egg-not-eggplant"),
        pytest.param("2 eggs", "egg noodles", False, id="egg-noodles-not-eggs"),
        pytest.param("1 cup half-and-half", "half and half", True, id="half-and-half"),
        pytest.param("1 cup diced tomatoes", "milk, tomatoes", True, id="any-pantry-item"),
    ],
)
def test_pantry_coverage_matches_pantry_items_as_whole_word_phrases(line, pantry_text, covered):
    if covered:
        assert coverage([line], pantry_text) == (1.0, [])
    else:
        assert coverage([line], pantry_text) == (0.0, [line])


@pytest.mark.parametrize(
    "staple",
    [
        "1 tsp salt",
        "1/4 tsp pepper",
        "1/2 tsp black pepper",
        "2 cups water",
        "1 cup ice",
        "1 tsp kosher salt",
        "1/4 tsp ground black pepper",
        "1/2 tsp freshly ground black pepper",
        "4 cups boiling water",
        "salt and pepper to taste",
    ],
)
def test_pantry_coverage_does_not_count_staples(staple):
    assert coverage(["1 lb ground beef", staple], "ground beef") == (1.0, [])


@pytest.mark.parametrize(
    "line",
    ["1 green pepper", "1 cup ice cream", "1 lb ground beef", "1 hot pepper"],
)
def test_pantry_coverage_counts_ingredients_that_only_resemble_staples(line):
    assert coverage(["1 onion", line], "onion") == (0.5, [line])


def test_pantry_coverage_lists_missing_lines_in_original_order():
    ingredients = ["2 cups flour", "3 eggs", "1 cup sugar", "1 cup milk", "1 tsp vanilla"]
    assert coverage(ingredients, "eggs, milk") == (
        2 / 5,
        ["2 cups flour", "1 cup sugar", "1 tsp vanilla"],
    )


def test_pantry_coverage_skips_lines_that_normalize_to_nothing():
    assert coverage(["2 eggs", "---", "(optional)", "1 cup"], "eggs") == (1.0, [])


@pytest.mark.parametrize(
    "ingredients",
    [
        pytest.param([], id="no-lines"),
        pytest.param(["1 tsp salt", "2 cups water"], id="only-staples"),
        pytest.param(["---", "1 cup"], id="only-empty-lines"),
    ],
)
def test_pantry_coverage_is_zero_without_countable_lines(ingredients):
    assert coverage(ingredients, "salt, water") == (0.0, [])


@pytest.mark.parametrize(
    ("pantry_text", "expected"),
    [
        pytest.param("", 0.0, id="empty-pantry"),
        pytest.param("chicken", 1 / 4, id="one-of-four"),
        pytest.param("chicken, onions", 2 / 4, id="two-of-four"),
        pytest.param("chicken, onions, garlic", 3 / 4, id="three-of-four"),
        pytest.param("chicken, onions, garlic, rice", 1.0, id="all"),
    ],
)
def test_pantry_coverage_is_fraction_of_countable_lines(pantry_text, expected):
    ingredients = [
        "2 lbs chicken thighs",
        "1 tsp kosher salt",
        "1 large onion, diced",
        "3 cloves garlic, minced",
        "2 cups water",
        "1 cup long grain rice",
    ]
    assert coverage(ingredients, pantry_text)[0] == expected


@pytest.mark.parametrize(
    ("avoid", "options", "error", "message"),
    [
        pytest.param(["gluten"], {}, ValueError, "unknown allergen", id="unknown-allergen"),
        pytest.param("dairy", {}, TypeError, "avoid must be", id="avoid-bare-string"),
        pytest.param([1], {}, TypeError, "allergen names as strings", id="avoid-non-string"),
        pytest.param([], {"k": 0}, ValueError, "k must be at least 1", id="k-zero"),
        pytest.param([], {"k": 2.5}, TypeError, "k must be an integer", id="k-float"),
        pytest.param([], {"k": True}, TypeError, "k must be an integer", id="k-bool"),
        pytest.param([], {"pool": 0}, ValueError, "pool must be between", id="pool-zero"),
        pytest.param([], {"pool": search.MAX_POOL + 1}, ValueError, "pool must be between",
                     id="pool-above-max"),
        pytest.param([], {"alpha": 1.5}, ValueError, "alpha must be between", id="alpha-above-one"),
        pytest.param([], {"alpha": -0.1}, ValueError, "alpha must be between", id="alpha-negative"),
        pytest.param([], {"alpha": math.nan}, ValueError, "alpha must be between", id="alpha-nan"),
        pytest.param([], {"alpha": "0.5"}, TypeError, "alpha must be a number", id="alpha-string"),
        pytest.param([], {"alpha": True}, TypeError, "alpha must be a number", id="alpha-bool"),
    ],
)
def test_search_rejects_invalid_arguments_before_searching(lexicon, avoid, options, error, message):
    with pytest.raises(error, match=message):
        search.search(None, {}, lexicon, "egg", avoid, **options)


@pytest.mark.parametrize(
    "options",
    [
        pytest.param({"k": 1, "alpha": 0, "pool": 1}, id="lower-bounds"),
        pytest.param({"alpha": 1, "pool": search.MAX_POOL}, id="upper-bounds"),
    ],
)
def test_search_returns_nothing_for_a_pantry_without_food(lexicon, options):
    assert search.search(None, {}, lexicon, " , ; !!", ["dairy"], **options) == []


def test_filter_allergens_drops_recipes_with_an_avoided_allergen(lexicon):
    hits = [("omelet", 4.0), ("salad", 3.0), ("stir_fry", 2.0), ("rice", 1.0)]
    kept = search.filter_allergens(hits, RECIPES, lexicon, ["egg"])
    assert kept == [("stir_fry", 2.0), ("rice", 1.0)]


def test_filter_allergens_keeps_every_hit_when_nothing_is_avoided(lexicon):
    hits = [("omelet", 4.0), ("salad", 3.0)]
    assert search.filter_allergens(hits, RECIPES, lexicon, []) == hits


def test_search_doubles_the_pool_until_enough_recipes_survive(lexicon):
    searcher = FakeSearcher([("omelet", 4.0), ("salad", 3.0), ("stir_fry", 2.0), ("rice", 1.0)])
    results = search.search(searcher, RECIPES, lexicon, "chicken", ["egg"], k=2, pool=1)
    assert searcher.requested_sizes == [1, 2, 4]
    assert [result["id"] for result in results] == ["stir_fry", "rice"]


def test_search_stops_growing_the_pool_once_the_index_is_exhausted(lexicon):
    searcher = FakeSearcher([("omelet", 4.0), ("salad", 3.0)])
    assert search.search(searcher, RECIPES, lexicon, "chicken", ["egg"], k=5, pool=2) == []
    assert searcher.requested_sizes == [2, 4]


def test_search_scores_blend_normalized_bm25_and_coverage(lexicon):
    searcher = FakeSearcher([("stir_fry", 10.0), ("rice", 5.0)])
    results = search.search(searcher, RECIPES, lexicon, "chicken, rice", [], alpha=0.5)
    assert [result["id"] for result in results] == ["rice", "stir_fry"]
    rice, stir_fry = results
    assert stir_fry["bm25"] == 1.0
    assert stir_fry["coverage"] == pytest.approx(1 / 3)
    assert stir_fry["score"] == pytest.approx(0.5 * 1.0 + 0.5 / 3)
    assert stir_fry["missing"] == ["2 tbsp soy sauce", "1 cup broccoli"]
    assert rice["bm25"] == 0.5
    assert rice["coverage"] == 1.0
    assert rice["score"] == pytest.approx(0.5 * 0.5 + 0.5 * 1.0)
    assert rice["title"] == "Chicken Thighs"


def test_search_with_alpha_one_keeps_bm25_order(lexicon):
    searcher = FakeSearcher([("stir_fry", 10.0), ("rice", 5.0)])
    results = search.search(searcher, RECIPES, lexicon, "chicken, rice", [], alpha=1)
    assert [result["id"] for result in results] == ["stir_fry", "rice"]


def test_search_returns_at_most_k_results(lexicon):
    searcher = FakeSearcher([("stir_fry", 10.0), ("rice", 5.0), ("salad", 2.0)])
    results = search.search(searcher, RECIPES, lexicon, "chicken", [], k=2)
    assert len(results) == 2
