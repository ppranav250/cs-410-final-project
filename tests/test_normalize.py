import pytest

from normalize import normalize_line, normalize_pantry

@pytest.mark.parametrize(
    ("line", "expected"),
    [
        pytest.param("2 Cups Chopped Onions", "onion", id="lowercase-unit-prep-plural"),
        pytest.param("1 (8 oz) package cream cheese, softened", "cream cheese",
                     id="parenthesized-quantity-and-prep-after-comma"),
        pytest.param("1 cup milk (whole)", "milk whole", id="text-in-parentheses-kept"),
        pytest.param("1 cup walnuts, toasted", "walnut toasted", id="text-after-comma-kept"),
        pytest.param("1/2 cup sugar", "sugar", id="ascii-fraction"),
        pytest.param("eggs; beaten!!", "egg", id="punctuation"),
        pytest.param("2 boxes", "", id="only-quantity-and-unit"),
        pytest.param("1 lb sea bass fillets", "sea bass fillet", id="double-s-not-singularized"),
    ],
)
def test_normalize_line_reduces_to_food_words(line, expected):
    assert normalize_line(line) == (expected, set())


@pytest.mark.parametrize(
    ("plural", "singular"),
    [
        pytest.param("3 tomatoes", "tomato", id="oes"),
        pytest.param("2 potatoes", "potato", id="oes-potato"),
        pytest.param("4 berries", "berry", id="ies"),
        pytest.param("2 peaches", "peach", id="ches"),
        pytest.param("3 radishes", "radish", id="shes"),
        pytest.param("2 cups peas", "pea", id="short-s"),
        pytest.param("1 lb asparagus", "asparagus", id="us-kept"),
        pytest.param("1 cup hummus", "hummus", id="us-kept-hummus"),
        pytest.param("2 zucchinis", "zucchini", id="is-plural-zucchinis"),
        pytest.param("3 kiwis", "kiwi", id="is-plural-kiwis"),
        pytest.param("1 tsp anis", "anis", id="short-is-word-kept"),
    ],
)
def test_normalize_line_singularizes_plurals(plural, singular):
    assert normalize_line(plural)[0] == singular


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        pytest.param("1 cup crème fraîche", "creme fraiche", id="accents-folded"),
        pytest.param("2 jalapeños", "jalapeno", id="tilde-folded"),
        pytest.param("½ cup sugar", "sugar", id="vulgar-fraction"),
        pytest.param("1 cup Bisquick™ baking mix", "bisquick baking mix", id="trademark-sign"),
        pytest.param("1 cup chocolate chips—semisweet", "chocolate chip semisweet", id="em-dash"),
    ],
)
def test_normalize_line_handles_unicode(line, expected):
    assert normalize_line(line) == (expected, set())


@pytest.mark.parametrize(
    ("line", "text", "free_of"),
    [
        pytest.param("1 cup gluten-free flour", "flour", {"wheat"}, id="gluten-free"),
        pytest.param("1/4 cup non-dairy creamer", "creamer", {"dairy"}, id="non-dairy"),
        pytest.param("1 cup dairy–free milk", "milk", {"dairy"}, id="dairy-free-en-dash"),
        pytest.param("1 cup milk-free chocolate", "chocolate", {"dairy"}, id="milk-free"),
        pytest.param("1 cup nut-free granola", "granola", {"tree_nut"}, id="nut-free"),
        pytest.param("1 cup peanut-free chocolate chips", "chocolate chip", {"peanut"},
                     id="peanut-free-is-not-nut-free"),
        pytest.param("1 cup soy-free, sesame-free spread", "spread", {"soy", "sesame"},
                     id="several-markers"),
        pytest.param("1 tsp egg replacer", "", {"egg"}, id="egg-replacer"),
        pytest.param("no eggs", "", {"egg"}, id="no-eggs"),
        pytest.param("without butter", "", {"dairy"}, id="without-butter"),
        pytest.param("flourless chocolate cake", "chocolate cake", {"wheat"}, id="flourless"),
        pytest.param("eggless mayonnaise", "mayonnaise", {"egg"}, id="eggless"),
    ],
)
def test_normalize_line_detects_and_removes_free_of_markers(line, text, free_of):
    assert normalize_line(line) == (text, free_of)


@pytest.mark.parametrize(
    ("line", "text"),
    [
        pytest.param("2 egg free-range", "egg free range", id="egg-free-range"),
        pytest.param("2 free-range eggs", "free range egg", id="free-range-eggs"),
        pytest.param("1 cup lactose-free milk", "lactose free milk", id="lactose-free"),
        pytest.param("1 cup whole milk", "whole milk", id="no-marker"),
    ],
)
def test_normalize_line_ignores_phrases_that_are_not_free_of_markers(line, text):
    assert normalize_line(line) == (text, set())


@pytest.mark.parametrize(
    "line",
    [
        pytest.param("1 cup half and half", id="words"),
        pytest.param("half-and-half", id="hyphens"),
        pytest.param("Half & Half", id="ampersand"),
        pytest.param("half n half", id="n"),
        pytest.param("half 'n' half", id="quoted-n"),
        pytest.param("Half-n-Half", id="hyphenated-n"),
        pytest.param("half–and–half", id="en-dashes"),
    ],
)
def test_normalize_line_gives_half_and_half_one_form(line):
    assert normalize_line(line) == ("half half", set())


@pytest.mark.parametrize(
    ("text", "items"),
    [
        pytest.param("milk, eggs; butter\ncheese", ["milk", "egg", "butter", "cheese"],
                     id="comma-semicolon-newline"),
        pytest.param("milk and eggs", ["milk", "egg"], id="and"),
        pytest.param("chicken & rice", ["chicken", "rice"], id="ampersand"),
        pytest.param("pasta with tomatoes", ["pasta", "tomato"], id="with"),
        pytest.param("rice or quinoa", ["rice", "quinoa"], id="or"),
        pytest.param("2 lbs chicken breasts, 1 cup half and half", ["chicken breast", "half half"],
                     id="quantities-and-units-stripped"),
        pytest.param("half & half and eggs", ["half half", "egg"], id="half-and-half-one-item"),
        pytest.param("salt and pepper", ["salt", "pepper"], id="staples-kept"),
        pytest.param("peanut butter", ["peanut butter"], id="multi-word-item"),
    ],
)
def test_normalize_pantry_splits_items(text, items):
    assert normalize_pantry(text) == items


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("", id="empty"),
        pytest.param("   ", id="spaces"),
        pytest.param("\n\n", id="newlines"),
        pytest.param(",;,", id="separators-only"),
        pytest.param("!!!", id="punctuation-only"),
        pytest.param("and or with", id="conjunctions-only"),
        pytest.param("2 cups", id="quantity-only"),
    ],
)
def test_normalize_pantry_returns_no_items_for_text_without_food(text):
    assert normalize_pantry(text) == []
