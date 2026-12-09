import pytest

from allergens import recipe_allergens, tag_line, tag_recipe


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        pytest.param("2 eggs", {"egg"}, id="egg"),
        pytest.param("1 cup heavy cream", {"dairy"}, id="cream"),
        pytest.param("1 lb shrimp", {"shellfish"}, id="shrimp"),
        pytest.param("1 cup whey protein", {"dairy"}, id="whey"),
        pytest.param("1 tsp sodium caseinate", {"dairy"}, id="caseinate"),
        pytest.param("1 tbsp casein", {"dairy"}, id="casein"),
        pytest.param("1/4 cup ghee", {"dairy"}, id="ghee"),
        pytest.param("1 cup crème fraîche", {"dairy"}, id="creme-fraiche-accented"),
        pytest.param("1 cup half-and-half", {"dairy"}, id="half-and-half"),
        pytest.param("2 tbsp soy sauce", {"wheat", "soy"}, id="soy-sauce"),
        pytest.param("1 tbsp oyster sauce", {"wheat", "shellfish"}, id="oyster-sauce"),
        pytest.param("1 tsp Worcestershire sauce", {"fish"}, id="worcestershire"),
        pytest.param("2 tbsp tahini", {"sesame"}, id="tahini"),
        pytest.param("1/2 cup pesto", {"tree_nut", "dairy"}, id="pesto"),
        pytest.param("1 tub Cool Whip", {"dairy"}, id="cool-whip"),
        pytest.param("1 cup Miracle Whip", {"egg"}, id="miracle-whip"),
        pytest.param("1 cup mayonnaise", {"egg"}, id="mayonnaise"),
        pytest.param("1 bottle beer", {"wheat"}, id="beer"),
        pytest.param("1/2 cup cashew butter", {"tree_nut"}, id="cashew-butter"),
    ],
)
def test_tag_recipe_finds_named_and_hidden_allergens(lexicon, line, expected):
    assert tag_recipe([line], lexicon) == expected


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        pytest.param("1/2 cup peanut butter", {"peanut"}, id="peanut-butter-not-dairy"),
        pytest.param("1 can coconut milk", set(), id="coconut-milk-not-dairy"),
        pytest.param("1 tsp cream of tartar", set(), id="cream-of-tartar-not-dairy"),
        pytest.param("1 can butter beans", set(), id="butter-beans-not-dairy"),
        pytest.param("1 head butter lettuce", set(), id="butter-lettuce-not-dairy"),
        pytest.param("1 cup rice flour", set(), id="rice-flour-not-wheat"),
        pytest.param("8 corn tortillas", set(), id="corn-tortilla-not-wheat"),
        pytest.param("1 bottle root beer", set(), id="root-beer-not-wheat"),
        pytest.param("1 lb oyster mushrooms", set(), id="oyster-mushroom-not-shellfish"),
        pytest.param("1 can water chestnuts", set(), id="water-chestnut-not-tree-nut"),
        pytest.param("1 cup walnut-sized pieces", set(), id="walnut-sized-not-tree-nut"),
    ],
)
def test_tag_recipe_respects_lexicon_exceptions(lexicon, line, expected):
    assert tag_recipe([line], lexicon) == expected


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        pytest.param("1 eggplant", set(), id="eggplant-not-egg"),
        pytest.param("1 tsp nutmeg", set(), id="nutmeg-not-nut"),
        pytest.param("1 cup shredded coconut", set(), id="coconut-not-nut"),
        pytest.param("1 butternut squash", set(), id="butternut-not-nut-or-dairy"),
        pytest.param("6 doughnuts", {"wheat"}, id="doughnut-is-its-own-wheat-term"),
        pytest.param("1 lb pizza dough", {"wheat"}, id="dough"),
    ],
)
def test_tag_recipe_matches_whole_words_only(lexicon, line, expected):
    assert tag_recipe([line], lexicon) == expected


def test_tag_line_does_not_match_a_term_inside_a_longer_word():
    lexicon = {"wheat": {"terms": ["dough"]}}
    assert tag_line("doughnut", lexicon, set()) == set()
    assert tag_line("pizza dough", lexicon, set()) == {"wheat"}


def test_tag_line_still_matches_a_term_outside_its_exception():
    lexicon = {"dairy": {"terms": ["butter"], "exceptions": ["peanut butter"]}}
    assert tag_line("peanut butter", lexicon, set()) == set()
    assert tag_line("peanut butter butter", lexicon, set()) == {"dairy"}


def test_tag_line_never_returns_allergens_declared_absent(lexicon):
    assert tag_line("milk egg", lexicon, {"dairy"}) == {"egg"}


@pytest.mark.parametrize(
    ("ingredients", "expected"),
    [
        pytest.param(["1 cup gluten-free flour"], set(), id="gluten-free-flour"),
        pytest.param(["1 cup dairy-free margarine"], set(), id="dairy-free-margarine"),
        pytest.param(["1 cup dairy-free margarine and 1 cup milk"], {"dairy"},
                     id="marker-does-not-reach-next-segment"),
        pytest.param(["1 cup dairy-free margarine", "1 cup milk"], {"dairy"},
                     id="marker-does-not-reach-next-line"),
        pytest.param(["1/2 cup egg substitute or 2 eggs"], {"egg"}, id="egg-substitute-or-eggs"),
        pytest.param(["1 tsp egg replacer"], set(), id="egg-replacer"),
        pytest.param(["1 cup lactose-free milk"], {"dairy"}, id="lactose-free-milk"),
        pytest.param(["1 cup gluten-free soy sauce"], {"soy"}, id="marker-removes-only-its-allergen"),
    ],
)
def test_tag_recipe_scopes_free_of_markers_to_their_segment(lexicon, ingredients, expected):
    assert tag_recipe(ingredients, lexicon) == expected


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        pytest.param("1 cup cooked rice and 2 tbsp flour", {"wheat"}, id="and"),
        pytest.param("1 cup coconut plus 1 cup milk", {"dairy"}, id="plus-does-not-join-coconut-milk"),
        pytest.param("chicken with cream", {"dairy"}, id="with"),
        pytest.param("1 cup almonds, or walnuts", {"tree_nut"}, id="comma-or"),
        pytest.param("1 cup shiitake or oyster mushrooms", set(),
                     id="oyster-mushroom-segment-stays-exception"),
        pytest.param("1 cup oysters or shiitake mushrooms", {"shellfish"},
                     id="oysters-in-own-segment"),
    ],
)
def test_tag_recipe_tags_each_segment_of_a_line(lexicon, line, expected):
    assert tag_recipe([line], lexicon) == expected


def test_tag_recipe_unions_allergens_across_lines(lexicon):
    ingredients = ["2 eggs", "1 cup milk", "2 cups flour", "1 tsp salt"]
    assert tag_recipe(ingredients, lexicon) == {"egg", "dairy", "wheat"}


def test_tag_recipe_of_no_ingredients_is_empty(lexicon):
    assert tag_recipe([], lexicon) == set()


@pytest.mark.parametrize(
    ("title", "ingredients", "expected"),
    [
        pytest.param("Lemon Shrimp And Rice", ["1 cup rice", "1 lemon"], {"shellfish"},
                     id="allergen-only-in-title"),
        pytest.param("Wacky Cake (No Eggs)",
                     ["1 1/2 cups flour", "1 cup sugar", "1 tsp vinegar", "1 cup water"],
                     {"wheat"}, id="no-eggs-in-title"),
        pytest.param("Gluten-Free Banana Bread", ["2 cups gluten-free flour", "3 ripe bananas"],
                     set(), id="gluten-free-title"),
        pytest.param("Gluten-Free Banana Bread", ["2 cups all-purpose flour", "3 ripe bananas"],
                     {"wheat"}, id="title-marker-does-not-cover-ingredients"),
        pytest.param("Carrot Cake with Cream Cheese Frosting", ["2 carrots"], {"wheat", "dairy"},
                     id="title-segments-not-joined-into-exception"),
        pytest.param("Oyster and Mushroom Chowder", ["1 onion"], {"shellfish"},
                     id="title-oyster-not-oyster-mushroom"),
        pytest.param("Eggplant Parmesan", ["1 eggplant"], {"dairy"}, id="eggplant-title-not-egg"),
    ],
)
def test_recipe_allergens_combines_title_and_ingredients(lexicon, title, ingredients, expected):
    recipe = {"title": title, "ingredients": ingredients}
    assert recipe_allergens(recipe, lexicon) == expected


def test_tag_recipe_tags_plural_ending_in_is(lexicon):
    assert tag_recipe(["4 paninis"], lexicon) == {"wheat"}
