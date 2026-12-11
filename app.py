import re
from dataclasses import dataclass

import streamlit as st
from pyserini.search.lucene import LuceneSearcher

from allergens import load_lexicon, recipe_allergens
from normalize import normalize_pantry
from search import DEFAULT_ALPHA, DEFAULT_K, INDEX_DIR, load_recipes, search

PAGE_TITLE = "What's In My Fridge"
APP_TITLE = "What's In My Fridge: Allergy-Aware Recipe Retrieval"
PANTRY_PLACEHOLDER = "e.g. chicken, rice, garlic, onion, soy sauce"

ALLERGEN_LABELS = {
    "dairy": "Dairy",
    "egg": "Eggs",
    "wheat": "Wheat",
    "soy": "Soy",
    "peanut": "Peanuts",
    "tree_nut": "Tree nuts",
    "fish": "Fish",
    "shellfish": "Shellfish",
    "sesame": "Sesame",
}

MIN_RESULTS = 5
MAX_RESULTS = 25
ALPHA_STEP = 0.05

LAST_SEARCH_KEY = "last_search"
MARKDOWN_SPECIAL_CHARACTERS = re.compile(r"([\\`*_{}\[\]()<>#+\-.!|~$:^&=])")


@dataclass(frozen=True)
class SearchRequest:
    pantry_text: str
    avoid: tuple
    k: int
    alpha: float


@st.cache_resource(show_spinner="Loading recipes...")
def load_recipe_collection():
    return load_recipes()


@st.cache_resource(show_spinner="Loading allergen lexicon...")
def load_allergen_lexicon():
    return load_lexicon()


@st.cache_resource(show_spinner="Opening the search index...")
def load_searcher():
    return LuceneSearcher(str(INDEX_DIR))


def markdown_line(text):
    """Return text as a single line of Markdown that renders literally.

    Runs of whitespace, including line breaks, become single spaces so that
    recipe text cannot start new paragraphs, list items or code blocks.
    """
    single_line = " ".join(text.split())
    return MARKDOWN_SPECIAL_CHARACTERS.sub(r"\\\1", single_line)


def count_phrase(count, singular, plural):
    if count == 1:
        return f"{count} {singular}"
    return f"{count} {plural}"


def allergen_label(key):
    if key in ALLERGEN_LABELS:
        return ALLERGEN_LABELS[key]
    return key.replace("_", " ").capitalize()


def allergen_labels(keys, lexicon):
    """Return readable labels for keys, in the order the lexicon lists them."""
    labels = []
    for key in lexicon:
        if key in keys:
            labels.append(allergen_label(key))
    return labels


def recipe_url(link):
    """Return an absolute https URL for a recipe link, or None if it is blank.

    RecipeNLG stores links without a scheme, such as "www.example.com/...".
    """
    link = link.strip()
    if link == "":
        return None
    lowered = link.lower()
    if lowered.startswith("https://") or lowered.startswith("http://"):
        return link
    return "https://" + link


def render_header():
    st.title(APP_TITLE, anchor=False)
    st.write(
        "List the ingredients you have and the allergens to avoid. Recipes are "
        "retrieved with BM25 and any recipe whose ingredients or title name an "
        "avoided allergen is removed. The rest are ranked by a blend of keyword match and pantry "
        "coverage, which you can adjust with the balance slider."
    )
    st.caption(
        "Allergen detection is keyword-based: it can miss allergens hidden in "
        "packaged products such as gravy or soup mixes, and it is not a "
        "substitute for reading ingredient labels."
    )


def render_inputs(lexicon):
    """Show the search form and return a SearchRequest when it is submitted."""
    with st.form("search_form"):
        pantry_text = st.text_area(
            "Ingredients you have",
            placeholder=PANTRY_PLACEHOLDER,
            help="Separate ingredients with commas.",
        )
        avoid = st.multiselect(
            "Allergens to avoid",
            options=list(lexicon),
            format_func=allergen_label,
            placeholder="Choose allergens",
        )
        alpha_column, count_column = st.columns(2)
        with alpha_column:
            alpha = st.slider(
                "Balance: pantry coverage to keyword match (BM25)",
                min_value=0.0,
                max_value=1.0,
                value=float(DEFAULT_ALPHA),
                step=ALPHA_STEP,
                help=(
                    "0 ranks by pantry coverage only and 1 by keyword match (BM25) "
                    "only; values in between blend the two."
                ),
            )
        with count_column:
            k = st.slider(
                "Number of results",
                min_value=MIN_RESULTS,
                max_value=MAX_RESULTS,
                value=DEFAULT_K,
            )
        submitted = st.form_submit_button("Find recipes", type="primary")

    if not submitted:
        return None
    return SearchRequest(
        pantry_text=pantry_text.strip(),
        avoid=tuple(avoid),
        k=k,
        alpha=alpha,
    )


def run_search(request, searcher, recipes, lexicon):
    """Run a search and return the state to remember for later reruns.

    match_count is the number of recipes, up to k, that match the pantry
    before allergen filtering. It is computed with a second, unfiltered
    search only when the filtered results fall short of k, so that short
    results can be attributed to the allergen filter or to the pantry.
    """
    state = {"request": request, "results": [], "match_count": 0}
    if request.pantry_text == "":
        return state

    results = search(
        searcher,
        recipes,
        lexicon,
        request.pantry_text,
        request.avoid,
        k=request.k,
        alpha=request.alpha,
    )
    match_count = len(results)
    if request.avoid and len(results) < request.k:
        unfiltered = search(
            searcher,
            recipes,
            lexicon,
            request.pantry_text,
            (),
            k=request.k,
            alpha=request.alpha,
        )
        match_count = len(unfiltered)

    state["results"] = results
    state["match_count"] = match_count
    return state


def render_empty_state(state, lexicon):
    request = state["request"]
    if not normalize_pantry(request.pantry_text):
        st.info(
            "None of those entries look like ingredients. Try plain food names "
            "such as chicken, rice or garlic."
        )
        return
    if state["match_count"] == 0:
        st.info(
            "No recipes matched these ingredients. Try adding more ingredients or "
            "checking the spelling."
        )
        return
    avoided = ", ".join(allergen_labels(request.avoid, lexicon))
    st.info(
        f"No matching recipe passed the allergen filter (avoiding: {avoided}). "
        "Try removing an allergen or adding more ingredients."
    )


def render_short_results_note(state):
    request = state["request"]
    shown = len(state["results"])
    matched = state["match_count"]
    if matched == shown:
        st.caption(f"Only {count_phrase(shown, 'recipe', 'recipes')} matched these ingredients.")
    elif matched < request.k:
        st.caption(
            f"Only {count_phrase(matched, 'recipe', 'recipes')} matched these "
            f"ingredients, and {shown} of them passed the allergen filter."
        )
    else:
        st.caption(
            f"Only {shown} of the {request.k} requested recipes passed the "
            "allergen filter."
        )


def render_bullet_list(lines):
    items = []
    for line in lines:
        items.append("- " + markdown_line(line))
    st.markdown("\n".join(items))


def render_numbered_list(lines):
    items = []
    for number, line in enumerate(lines, start=1):
        items.append(f"{number}. " + markdown_line(line))
    st.markdown("\n".join(items))


def render_result(rank, result, recipe, lexicon):
    title = markdown_line(result["title"]) or "Untitled recipe"
    coverage_percent = round(result["coverage"] * 100)

    with st.container(border=True):
        st.subheader(f"{rank}. {title}", anchor=False)

        score_column, coverage_column, keyword_column = st.columns(3)
        score_column.metric("Score", f"{result['score']:.2f}")
        coverage_column.metric("Pantry coverage", f"{coverage_percent}%")
        keyword_column.metric("Keyword match (BM25)", f"{result['bm25']:.2f}")
        st.progress(result["coverage"])

        st.markdown("**Missing ingredients**")
        if result["missing"]:
            render_bullet_list(result["missing"])
        else:
            st.write("You have everything.")

        detected = allergen_labels(recipe_allergens(recipe, lexicon), lexicon)
        if detected:
            st.caption("Detected allergens: " + ", ".join(detected))
        else:
            st.caption("Detected allergens: none")

        url = recipe_url(recipe.get("link", ""))
        if url is not None:
            st.link_button("View original recipe", url)

        with st.expander("Full recipe"):
            st.markdown("**Ingredients**")
            render_bullet_list(recipe["ingredients"])
            st.markdown("**Directions**")
            render_numbered_list(recipe["directions"])


def render_results(state, recipes, lexicon):
    request = state["request"]
    if request.pantry_text == "":
        st.info("Enter at least one ingredient, for example: chicken, rice, garlic.")
        return

    results = state["results"]
    if not results:
        render_empty_state(state, lexicon)
        return

    st.subheader(f"Top {count_phrase(len(results), 'recipe', 'recipes')}", anchor=False)
    if request.avoid:
        avoided = ", ".join(allergen_labels(request.avoid, lexicon))
        st.caption(f"Avoiding: {avoided}")
    if len(results) < request.k:
        render_short_results_note(state)

    for rank, result in enumerate(results, start=1):
        render_result(rank, result, recipes[result["id"]], lexicon)


def main():
    st.set_page_config(page_title=PAGE_TITLE, layout="centered")
    render_header()

    recipes = load_recipe_collection()
    lexicon = load_allergen_lexicon()
    searcher = load_searcher()

    request = render_inputs(lexicon)
    if request is not None:
        st.session_state[LAST_SEARCH_KEY] = run_search(request, searcher, recipes, lexicon)

    state = st.session_state.get(LAST_SEARCH_KEY)
    if state is None:
        st.info(
            "Enter the ingredients you have, choose any allergens to avoid, "
            "and select Find recipes."
        )
        return
    render_results(state, recipes, lexicon)


if __name__ == "__main__":
    main()
