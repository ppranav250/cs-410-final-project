# What's In My Fridge: Allergy-Aware Recipe Retrieval

Given the ingredients you have and the allergens you avoid, this tool searches 200,000 RecipeNLG recipes with BM25, removes recipes whose ingredients or title match an avoided allergen in its keyword lexicon (including hidden sources such as whey or soy sauce), and ranks the rest by how much of each recipe your pantry already covers. Each result lists the ingredients you still need. It runs as a command-line tool and as a Streamlit web app.

## Setup

Requires Python 3.11 and JDK 21. Run every command from the repository root.

```bash
conda create -n fridge python=3.11
conda activate fridge
brew install openjdk@21
conda env config vars set JAVA_HOME=/opt/homebrew/opt/openjdk@21/libexec/openjdk.jdk/Contents/Home
conda deactivate && conda activate fridge
pip install -r requirements.txt
```

On an Intel Mac, replace `/opt/homebrew` with `/usr/local`. Download RecipeNLG (about 2.3 GB) from its official site (<https://recipenlg.cs.put.poznan.pl/>) or the Hugging Face mirror, then build the corpus and the index:

```bash
curl -L -o data/raw/full_dataset.csv \
  https://huggingface.co/datasets/Mahimas/recipenlg/resolve/main/RecipeNLG.csv
python prepare_data.py    # samples 200,000 recipes (--n 200000 --seed 42)
python build_index.py     # writes the Lucene index to indexes/recipes
```

## Usage

```bash
python search.py --pantry "chicken, broccoli, garlic, ginger, rice" --avoid soy wheat --k 5
```

Prints the top 5 recipes not flagged for soy or wheat with their score, normalized BM25, pantry coverage and missing ingredients. Other flags: `--k` (default 10), `--alpha` (default 0.5) and `--pool` (default 200); `--avoid` accepts `dairy egg wheat soy peanut tree_nut fish shellfish sesame`.

```bash
streamlit run app.py
```

Opens a form for the pantry, the allergens to avoid, the ranking balance and the number of results, and shows each result with its coverage, missing ingredients, detected allergens and full recipe.

Run the tests with `python -m pytest` (180 tests; no dataset or index needed).

## How it works

**Normalization (`normalize.py`).** Ingredient lines, titles and pantry text are folded to lowercase ASCII, stripped of quantities, units, preparation words and filler, and singularized. Multi-word products that contain "and" (half and half, bread and butter pickles) are kept as single terms.

**Allergen tagging (`allergens.py`, `allergen_lexicon.json`).** A lexicon of terms and exceptions for nine allergens maps ingredients to allergens, including hidden sources (whey to dairy, soy sauce to wheat and soy, worcestershire to fish) and excluding look-alikes (peanut butter is not dairy, coconut milk is not dairy). Each line is split into phrases and matched as whole words, so "eggplant" is not egg. Free-of markers such as "gluten-free" exempt only their own phrase. Titles are tagged too; a free-of marker in a title covers the whole title. The `wheat` key covers all gluten grains. When in doubt the lexicon flags, since a missed allergen is worse than a false one.

**BM25 retrieval (`build_index.py`, `search.py`).** Pyserini indexes each recipe's title and ingredient lines. The query is the normalized pantry, scored with BM25 at Pyserini's defaults (k1 = 0.9, b = 0.4).

**Allergen filter (`search.py`).** Candidates whose ingredients or title contain an avoided allergen are removed. The candidate pool starts at 200 BM25 hits and doubles, up to 6,400, until at least `k` recipes survive.

**Pantry coverage (`search.py`).** Coverage is the share of a recipe's ingredient lines that contain a pantry item as a whole-word phrase. Staples (salt, pepper, water, ice) are not counted. Uncovered lines are returned as the missing ingredients.

**Blended score (`search.py`).** Surviving recipes are ranked by

```
score = alpha * (bm25 / max_bm25) + (1 - alpha) * coverage
```

where `max_bm25` is the highest BM25 score among surviving candidates and `alpha` defaults to 0.5.

## Evaluation

Thirty queries (`eval/queries.json`) pair a pantry with one to three avoided allergens. The top 10 results of the BM25 baseline and of the full system at five alpha values were pooled (692 query–recipe pairs) and graded 0/1/2 by LLM judges under a written rubric (`eval/rubric.txt`). The judges saw only the pantry, the avoid list and the ingredients, and any recipe containing an avoided allergen is graded 0. The author labelled a random 50-recipe sample blind: exact agreement with the LLM labels is 0.88 and Cohen's kappa is 0.82 (`eval/agreement.md`).

| System | P@5 | Strict P@5 | nDCG@10 | Judge-detected violation rate |
| --- | ---: | ---: | ---: | ---: |
| BM25 baseline | 0.447 | 0.193 | 0.359 | 0.557 |
| Full system (alpha = 0.5) | **0.913** | **0.553** | **0.807** | **0.080** |

Strict P@5 counts only grade-2 recipes. The judge-detected violation rate is the share of top-10 results graded 0; every 0 in these labels is an allergen violation.

- The full system is better on nDCG@10 and P@5 by a paired t-test over the 30 queries (p < 0.001 for both).
- Much of the gain comes from the allergen filter itself, because unsafe recipes are graded 0: BM25 order after filtering (alpha = 1) already reaches 0.756 nDCG@10. Coverage ranking raises nDCG@10 to 0.807 (not significant, p = 0.10) and Strict P@5 from 0.387 to 0.553, at a small cost in P@5 (0.940 to 0.913).
- The full system cuts unsafe results from 55.7% to 8.0%; with BM25 order after filtering the rate is 4.7%, so coverage ranking surfaces more unsafe recipes. The system's own lexicon reports 0.0%, but it is the same lexicon the filter uses, so it measures consistency, not safety.
- Lower alpha scored higher on nDCG@10 and Strict P@5 for these queries (nDCG@10 0.828 at alpha = 0), though not on P@5. The default of 0.5 was not tuned on them.

Full metrics, the alpha sweep and the significance tests are in [`eval/results.md`](eval/results.md); `python evaluate.py` regenerates it.

## Limitations

- **Allergens hidden in packaged or prepared products are missed.** All 24 unsafe full-system results involve products such as condensed tomato or cream soups, soup mixes, bottled ranch, prepared mashed potatoes and filled pasta, whose ingredient lines do not name the allergen. Product-level lexicon entries or an ingredient database are the main future work.
- **Detection is lexicon-based and not medical-grade.** It can miss brands and misspellings, ignores cross-contact, and does not replace reading labels.
- **Title tagging over-flags.** A title that mentions an allergen removes the recipe even when the ingredients are safe.
- **The relevance labels are LLM-generated.** Product calls rely on the model's knowledge of labels, the spot-check covers 50 of 692 judgments, and grading unsafe recipes 0 ties relevance to safety.
- **The evaluation is small.** It uses 30 queries with pooled judgments, untuned BM25 parameters and a 200,000-recipe sample of user-generated recipes.

## Project structure

```text
prepare_data.py          samples RecipeNLG into the corpus and recipe records
build_index.py           builds the Lucene index with Pyserini
normalize.py             ingredient normalization and phrase splitting
allergens.py             allergen tagging of ingredient lines and titles
allergen_lexicon.json    terms and exceptions for the nine allergens
search.py                retrieval, allergen filter, pantry coverage, scoring and CLI
app.py                   Streamlit web app
make_queries.py          pools results into the judging sheet
evaluate.py              metrics, significance tests and alpha sweep
spotcheck.py             spot-check sampling and label agreement
eval/queries.json        the 30 evaluation queries
eval/rubric.txt          relevance rubric
eval/judgments_todo.csv  blank judging sheet of 692 pooled query–recipe pairs
eval/judgments.csv       relevance labels
eval/adjudication.csv    adjudicated allergen calls for keyword-flagged rows
eval/label_history.csv   label of each pooled recipe at each labelling stage
eval/spotcheck.csv       author labels for the 50-recipe sample
eval/agreement.md        author vs LLM label agreement
eval/results.md          evaluation report
tests/conftest.py        shared pytest fixtures
tests/test_normalize.py  normalization tests
tests/test_allergens.py  allergen tagging tests
tests/test_search.py     coverage, filtering and ranking tests
requirements.txt         pinned dependencies
data/, indexes/          gitignored dataset and index
```

## Dataset citation

Michał Bień, Michał Gilski, Martyna Maciejewska, Wojciech Taisner, Dawid Wisniewski, and Agnieszka Lawrynowicz. 2020. "RecipeNLG: A Cooking Recipes Dataset for Semi-Structured Text Generation." In *Proceedings of the 13th International Conference on Natural Language Generation (INLG 2020)*, pages 22–28. <https://aclanthology.org/2020.inlg-1.4/>

## AI assistance

This project used Claude Opus 5.5 (Anthropic, accessed through Claude Code, December 2026) for implementation help and to generate the relevance labels in `eval/judgments.csv` under the rubric in `eval/rubric.txt`. The system design, data choices and evaluation design are the author's, and the author's blind 50-recipe spot-check (`eval/agreement.md`) measures agreement with the LLM labels.

## Author

Pranav Palagummi (psp6), CS 410 Text Information Systems, Fall 2026, University of Illinois Urbana-Champaign.
