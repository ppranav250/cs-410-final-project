# What's In My Fridge: Allergy-Aware Recipe Retrieval

Recipe search that starts from the ingredients you have, removes recipes containing allergens you avoid, and ranks the rest by how much of each recipe you can already make.

Pranav Palagummi (psp6), CS 410 Text Information Systems, UIUC, Fall 2026

## Overview

Recipe search engines are built around dish names ("chicken curry"). A user with a fridge of leftovers and a food allergy has a different need: given ingredients on hand and allergens to avoid, find dishes they can cook now that are safe to eat. Allergens are often hidden in compound ingredients that never name them, such as whey (dairy), soy sauce (wheat and soy) or worcestershire sauce (fish), so keyword search alone returns many unsafe recipes.

This project indexes 200,000 recipes from the RecipeNLG dataset and, for a pantry list and a set of avoided allergens:

1. retrieves candidate recipes with BM25,
2. removes every candidate whose ingredients or title contain an avoided allergen, including hidden sources,
3. re-ranks the survivors by a blend of BM25 score and pantry coverage, the share of the recipe's ingredients already in the pantry,
4. lists the ingredients each recipe still needs.

It ships as a command-line tool (`search.py`) and a Streamlit web app (`app.py`), with an evaluation over 30 queries using pooled relevance judgments produced by LLM judges and spot-checked by the author.

## How it works

### Data preparation

`prepare_data.py` reads `data/raw/full_dataset.csv`, keeps the `title`, `ingredients`, `directions`, `link` and `NER` columns, drops rows without a title or ingredients, drops duplicate (title, ingredients) pairs and samples 200,000 recipes with seed 42. Recipes whose ingredient list parses to nothing are skipped. Each recipe gets a document id `r000000`, `r000001`, ... and is written twice:

- `data/processed/corpus/recipes.jsonl`: `{"id", "contents"}`, where `contents` is the title followed by the ingredient lines, one per line. This is the text that is indexed.
- `data/processed/recipes.jsonl`: the full record (`id`, `title`, `ingredients`, `ner`, `directions`, `link`) used for filtering, coverage and display.

### Indexing

`build_index.py` runs Pyserini's Lucene indexer (`JsonCollection`, `DefaultLuceneDocumentGenerator`, 4 threads, with positions, document vectors and raw documents stored) and writes the index to `indexes/recipes`. Directions are not indexed: the system matches on what a recipe contains, not on how it is cooked.

### Normalization (`normalize.py`)

Ingredient lines, titles and pantry input go through the same normalization:

- Accented letters are folded to ASCII ("crème fraîche" to "creme fraiche"), unicode dashes become "-", and trademark and copyright signs are removed.
- Multi-word products that contain a separator word get one canonical form: every spelling of "half and half" becomes `half-half`, and likewise "bread and butter" pickles, "Shake 'n Bake" and "black bean and garlic sauce". This keeps them intact when lines are split on "and".
- Text is lowercased and non-letters are removed. Units (`cup`, `tbsp`, `oz`, `can`, ...), preparation words (`chopped`, `melted`, `fresh`, ...) and filler words (`of`, `optional`, `taste`, ...) are dropped.
- Words are singularized with simple suffix rules ("tomatoes" to "tomato", "berries" to "berry", "zucchinis" to "zucchini").
- Text after commas and inside parentheses is kept, because that is often where an allergen appears ("1 cup cream, or whole milk").

Pantry text is split into items on the same separators used for ingredient phrases (below), so "milk and eggs" gives two items while "half and half" stays one.

### Allergen tagging (`allergens.py`, `allergen_lexicon.json`)

The lexicon has 9 allergen keys. Each key has a list of terms and, for most keys, a list of exceptions. Terms and exceptions are stored in normalized form.

| Key | Examples of hidden or indirect sources tagged | Examples of exceptions |
| --- | --- | --- |
| `dairy` | whey, ghee, casein, buttermilk, half and half | peanut butter, coconut milk, cocoa butter, almond milk |
| `egg` | mayonnaise, meringue, aioli | pancake syrup, waffle iron, custard powder |
| `wheat` | soy sauce, teriyaki sauce, panko, couscous, seitan, barley, rye, malt, beer | corn tortilla, rice flour, rice noodle, buckwheat flour |
| `soy` | soy sauce, tofu, miso, edamame, tamari, soy lecithin | sunflower lecithin |
| `peanut` | peanut oil, groundnut, satay | (none) |
| `tree_nut` | pesto, marzipan, praline, nutella, almond milk | water chestnut, grape nut, "walnut size" |
| `fish` | fish sauce, anchovy, worcestershire sauce, imitation crab, furikake | cowboy caviar, eggplant caviar, seafood seasoning |
| `shellfish` | shrimp paste, oyster sauce | oyster mushroom, crab apple, scallop squash |
| `sesame` | tahini, hummus, za'atar, furikake | carrot halva, semolina halva |

The `wheat` key covers gluten grains in general (barley, rye, spelt, farro, malt, beer and others), so a user avoiding gluten selects `wheat`. Oats are not tagged.

Matching rules:

- **Whole words only.** A term matches only as a whole-word phrase, so `egg` does not match "eggplant" and `nut` does not match "nutmeg". An exception is removed from the text before that allergen's terms are checked, so "peanut butter" is not dairy but "peanut butter and butter" still is.
- **Phrase scoping.** Each ingredient line is split into phrases on commas, semicolons, slashes, parentheses, brackets, "&" and the words "and", "or", "with" and "plus". Each phrase is tagged separately, so words from different ingredients never join into a term ("coconut plus milk" is not read as "coconut milk").
- **Free-of markers.** Markers such as "gluten-free", "dairy-free", "non-dairy", "egg replacer", "no eggs", "without butter", "eggless" and "flourless" exempt only their own phrase from the named allergen. "1 cup gluten-free soy sauce" is tagged soy but not wheat; "2 cups flour, gluten-free or regular" is still tagged wheat. "free-range" is not a marker.
- **Titles.** Recipe titles are tagged as well, because some recipes name an allergen only in the title ("Lemon Shrimp And Rice" with no shrimp line). A free-of marker anywhere in a title covers the whole title ("Flourless Chocolate Cake" is not tagged wheat). Title markers do not exempt ingredient lines.
- **Recall over precision.** When in doubt, the lexicon flags. A missed allergen can harm the user; a false flag only removes one recipe from a large candidate pool.

For speed, each lexicon is compiled once into lookup tables keyed by word n-grams: terms are found by looking up every run of consecutive words in a phrase, and only exceptions whose words all occur in the phrase are tried. This gives the same result as checking every term and exception in turn.

### Retrieval

The query is the normalized pantry items joined by spaces. `search.py` runs Pyserini's `LuceneSearcher` on `indexes/recipes` with BM25 at Pyserini's default parameters (k1 = 0.9, b = 0.4); no parameters were tuned.

### Allergen filtering

The filter removes every candidate whose ingredients or title contain an avoided allergen. Because filtering can remove most candidates (for example, avoiding wheat removes most baking recipes), the candidate pool grows as needed: it starts at 200 BM25 hits (`--pool`), and while fewer than `k` recipes survive the pool doubles, stopping when enough survive, when the index has no more matches, or when the pool reaches 6,400. Allergen tags are cached across rounds, so each recipe is tagged once per search.

### Pantry coverage

Coverage is the share of a recipe's countable ingredient lines that contain some pantry item as a whole-word phrase after normalization. Matching is forward-only: the pantry item must appear in the ingredient line. "butter" covers "1 cup unsalted butter", but "peanut butter" does not cover "1 cup butter", and "egg noodles" does not cover "2 eggs". (An earlier version matched in both directions, which credited a pantry's "peanut butter" for a recipe's "butter".)

Staples are not counted: salt, pepper, black pepper, water and ice, plus variants made only of a staple and its modifiers, such as "kosher salt", "coarse ground black pepper" or "boiling water". "hot pepper" is not a staple. Lines that normalize to nothing are not counted either. A recipe with no countable lines gets a coverage of 0. Uncovered lines are returned in their original text as the missing-ingredient list.

### Scoring

Each surviving candidate gets

```
score = alpha * (bm25 / max_bm25) + (1 - alpha) * coverage
```

where `bm25` is the candidate's raw BM25 score, `max_bm25` is the highest raw BM25 score among the candidates that passed the allergen filter, and `alpha` defaults to 0.5. `alpha = 1` keeps BM25 order; `alpha = 0` ranks by coverage only. Results are sorted by score, ties broken by normalized BM25, and the top `k` are returned.

## Setup

Tested on an Apple Silicon Mac with Python 3.11 and OpenJDK 21. Run all commands from the repository root: `prepare_data.py` and `build_index.py` use paths relative to the working directory.

### 1. Python environment

```bash
conda create -n fridge python=3.11
conda activate fridge
```

### 2. Java 21

Pyserini 1.6.0 runs Lucene through Java and requires JDK 21.

```bash
brew install openjdk@21
conda env config vars set JAVA_HOME=/opt/homebrew/opt/openjdk@21/libexec/openjdk.jdk/Contents/Home
conda deactivate && conda activate fridge
java -version   # should report version 21
```

`conda env config vars set` stores `JAVA_HOME` in the `fridge` environment so it is set on every activation. On an Intel Mac the Homebrew prefix is `/usr/local` instead of `/opt/homebrew`.

### 3. Python packages

```bash
pip install -r requirements.txt
```

`requirements.txt` pins every package from the working environment, including transitive dependencies.

### 4. Dataset

RecipeNLG is distributed from its official site, <https://recipenlg.cs.put.poznan.pl/>, as a zip containing `full_dataset.csv`. The official site was unavailable during this project, so the same CSV was taken from the Hugging Face mirror [`Mahimas/recipenlg`](https://huggingface.co/datasets/Mahimas/recipenlg), where the file is named `RecipeNLG.csv` (about 2.3 GB, 2.23 million recipes). Either source works; save the CSV as `data/raw/full_dataset.csv`:

```bash
curl -L -o data/raw/full_dataset.csv \
  https://huggingface.co/datasets/Mahimas/recipenlg/resolve/main/RecipeNLG.csv
```

### 5. Prepare the corpus

```bash
python prepare_data.py            # defaults: --n 200000 --seed 42
```

| Flag | Default | Meaning |
| --- | --- | --- |
| `--n` | 200000 | number of recipes to sample (capped at the number available) |
| `--seed` | 42 | random seed for sampling |

### 6. Build the index

```bash
python build_index.py
```

This writes the Lucene index to `indexes/recipes` (about 81 MB for 200,000 recipes).

## Usage

### Command line

```bash
python search.py --pantry "chicken, broccoli, garlic, ginger, rice" --avoid soy wheat --k 5
```

| Flag | Default | Meaning |
| --- | --- | --- |
| `--pantry` | required | comma-separated ingredients you have |
| `--avoid` | none | zero or more of `dairy egg wheat soy peanut tree_nut fish shellfish sesame` |
| `--k` | 10 | number of results |
| `--alpha` | 0.5 | weight of normalized BM25 against pantry coverage, between 0 and 1 |
| `--pool` | 200 | initial number of BM25 candidates, at most 6400 |

Output of the command above (Java startup log lines removed):

```text
 1. Broccoli, Chicken And Rice Casserole
    score=0.873  bm25=0.946  coverage=0.800
    missing: 1 cup cheddar cheese, shredded
 2. Chicken, Broccoli and Rice
    score=0.850  bm25=0.951  coverage=0.750
    missing: 3 -4 tablespoons canola oil; 14 cup butter
 3. Chicken and Rice Casserole
    score=0.846  bm25=0.858  coverage=0.833
    missing: 1 cup shredded cheddar cheese, divided
 4. Ginger Broccoli
    score=0.814  bm25=0.960  coverage=0.667
    missing: 1 tablespoon canola oil; 1 tablespoon fish sauce (see Tip)
 5. Hainanese Chicken Rice Made Easy For Two
    score=0.813  bm25=0.825  coverage=0.800
    missing: sesame oil; shrimp paste (found in Oriental groceries)
```

`bm25` is the normalized score (raw score divided by the best surviving raw score). Missing lines are shown as they appear in the dataset, including its typos ("14 cup butter" is "1/4 cup butter" in the source with the slash lost).

### Web app

```bash
streamlit run app.py
```

The form takes the pantry as free text, the allergens to avoid as a multiselect, a balance slider for `alpha` (0 to 1 in steps of 0.05, default 0.5) and a result count (5 to 25, default 10). Each result shows the score, pantry coverage as a percentage and a progress bar, the normalized BM25 score, the missing ingredients, the allergens detected in the recipe, a link to the original recipe and an expandable full recipe with ingredients and directions. When fewer recipes than requested are shown, the app says whether the pantry matched too few recipes or the allergen filter removed them.

### Tests

```bash
python -m pytest
```

The 180 tests in `tests/` cover normalization, allergen tagging (hidden sources, exceptions, whole-word matching, free-of scoping, titles) and search (coverage, staples, argument validation, pool doubling, score blending). They use a stub searcher and need neither the dataset nor the index.

## Evaluation

### Queries

`eval/queries.json` holds 30 queries. Each has a `qid`, a `pantry` string, an `avoid` list and a one-line `description` of the user's intent, for example q04: pantry "chicken, broccoli, garlic, ginger, green onions, rice", avoid `soy` and `wheat`, "Chinese chicken and broccoli stir-fry without soy sauce or wheat". The queries span cuisines and meal types; every allergen appears in at least 3 queries, 19 queries avoid two or more allergens, and no pantry contains an avoided allergen.

### Pooling

`make_queries.py` builds the judging pool. For each query it takes the top 10 results of:

- the BM25 baseline: plain BM25 on the normalized pantry, with no allergen filter and no re-ranking;
- the full system at each alpha in {0, 0.25, 0.5, 0.75, 1}.

The union of these 6 rankings gives 692 pooled documents (16 to 29 per query). Within each query the rows are sorted and then shuffled with the qid as seed, so the order is reproducible but does not reveal which system retrieved a recipe. The sheet `eval/judgments_todo.csv` has the columns `qid, pantry, avoid, description, docid, title, ingredients, relevance`, with `relevance` blank.

### Judging scheme

Each pooled recipe gets a graded label: 2 = a good match for the pantry and the restrictions, 1 = a partial match, 0 = not useful. The full rubric is in `eval/rubric.txt`; the summary printed by `make_queries.py` is:

```text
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
      allergen. An allergen violation is always 0.
```

The rubric decides allergen presence from ingredient knowledge, not from the system's lexicon. A packaged product named without its own ingredients (a condensed soup, a soup mix, gravy, margarine, filled pasta) counts as a violation only if the standard best-selling US version declares the avoided allergen on its label. Optional ingredients and "A or B" lines with an allergen-free choice are not violations. The rubric does not say whether `wheat` covers other gluten grains; see the override below.

Because every recipe containing an avoided allergen is graded 0, the relevance metrics reward the allergen filter directly: part of any relevance gain over BM25 comes from removing unsafe recipes, not only from pantry-coverage ranking. The results below separate the two.

### Relevance judgments

The labels in `eval/judgments.csv` were generated by LLM judges (Claude), not by the author. A random sample is labelled blind by the author to measure agreement (see [Label agreement](#label-agreement)). `eval/label_history.csv` records each row's first-pass, recalibrated and final label; the judge prompts are not included, the rubric is.

1. **Blind batches.** The 692 pooled rows were split by query into six batches of five queries (107 to 126 rows), each labelled by a separate judge. A judge saw only the query id, the pantry, the avoid list, the document id and the recipe's ingredient lines: no titles, no query descriptions, no ranks, no indication of which system retrieved a recipe, and no access to the code or the allergen lexicon.
2. **One written rubric.** After the first pass the judges disagreed on packaged products; for example, the same recipe with Campbell's cream soup was a soy violation in one batch and safe in another. All six judges then re-checked their batches against the single written rubric in `eval/rubric.txt`. This changed 111 of the 692 labels, mostly between 2 and 1.
3. **Adjudication.** 159 rows flagged by a keyword search for packaged products and optional ingredients were re-decided by one adjudicator. The search left out products in the query's own pantry and added every recipe pooled for two queries with conflicting allergen calls. Being a keyword screen, it also flagged some rows with plain allergen ingredients and missed a few product rows (for example, seasoned nori and a wheat-gluten sausage), which kept the batch judges' labels. The adjudicator did not see the existing labels and made one decision per product, applied to every row (for example, Campbell's condensed cream soups declare wheat, milk and soy; condensed tomato soup declares wheat; generic bouillon declares none of the nine allergens). A row the adjudicator found unsafe became 0, a row where it overturned a violation took the adjudicator's grade, and every other row kept the judge's grade. This changed 7 labels, one of which the override below reverses. Each decision and its reason is in `eval/adjudication.csv`.
4. **One manual override.** The written rubric did not say whether `wheat` includes other gluten grains, and the adjudicator ruled that barley is not wheat. After judging, the one affected row (q14, r110413, "3/4 c. barley") was set back to 0 using the system's definition, under which `wheat` covers all gluten grains. That recipe appears only in the BM25 baseline's top 10 (at rank 10), so the override lowers the baseline's scores slightly and does not affect any full-system result.

The final labels are 187 zeros, 278 ones and 227 twos. Every 0 is an allergen violation: no pooled recipe was judged unrelated to its pantry. No recipe pooled for two queries is a violation for one query and safe for another query that avoids the same allergens.

**Author spot-check.** `spotcheck.py create` draws 50 pooled rows at random (seed 410, 23 queries) into `eval/spotcheck.csv`, showing the same fields the judges saw with the relevance column blank. The author labels them without seeing the LLM labels, and `spotcheck.py score` reports exact agreement, Cohen's kappa and the confusion matrix in `eval/agreement.md`.

### Metrics

`evaluate.py` scores the baseline, the full system at alpha = 0.5 and the full alpha sweep:

| Metric | Definition |
| --- | --- |
| P@5 | share of the top 5 results with relevance >= 1 (ranx `precision@5`) |
| Strict P@5 | share of the top 5 results with relevance 2 (ranx `precision@5-l2`) |
| nDCG@10 | graded nDCG over the top 10 with the label (0, 1 or 2) as gain (ranx `ndcg@10`) |
| Graded-0 rate | share of all returned top-10 results labelled 0, micro-averaged over all returned results; the number of queries with at least one such result is reported alongside. Since every 0 in these judgments is an allergen violation, this is the judge-detected violation rate. It does not depend on the system's lexicon |
| Violation rate | share of all returned top-10 results whose ingredient lines contain an avoided allergen according to `allergens.tag_recipe`, the system's own lexicon; reported as a consistency check only |
| Judged@10 | share of returned top-10 results that have a judgment; unjudged results count as non-relevant |

The baseline and the full system are compared on nDCG@10 and P@5 with a two-sided paired Student's t-test over the 30 queries (ranx `compare`).

### Reproducing

```bash
python make_queries.py      # writes eval/judgments_todo.csv and prints the guidelines
# fill the relevance column with 0, 1 or 2 and save the completed sheet as eval/judgments.csv
python evaluate.py          # prints the report and writes eval/results.md
python spotcheck.py create  # writes the blank 50-row sample eval/spotcheck.csv
# label eval/spotcheck.csv without looking at eval/judgments.csv
python spotcheck.py score   # agreement and Cohen's kappa, written to eval/agreement.md
```

`make_queries.py` and `evaluate.py` accept `--queries` (default `eval/queries.json`); `make_queries.py` accepts `--output` (default `eval/judgments_todo.csv`); `evaluate.py` accepts `--judgments` (default `eval/judgments.csv`) and `--output` (default `eval/results.md`). `evaluate.py` accepts sheets re-saved by spreadsheet programs (byte order mark, semicolon delimiters, Windows-1252, labels such as "2.0"), rejects blank or invalid labels, and warns if the judged documents no longer match the current pool.

### Results

The full report, including metric definitions, is `eval/results.md`, generated by `evaluate.py`. Every system's top 10 is fully judged (Judged@10 = 1.000 everywhere), so no result is scored as non-relevant only because it was unjudged.

#### Safety

The primary safety measure is the judge-detected violation rate: the share of returned top-10 results that the judges found to contain an avoided allergen, decided from the ingredients without the system's lexicon.

| System | Judge-detected violation rate | Queries with a judge-detected violation | Lexicon violation rate (consistency check) |
| --- | ---: | ---: | ---: |
| BM25 baseline | 0.557 (167 / 300) | 30 / 30 | 0.537 (161 / 300) |
| Full system (alpha = 0.5) | **0.080** (24 / 300) | 10 / 30 | 0.000 (0 / 300) |

The allergen filter removes most unsafe results: an unfiltered BM25 search returns a recipe with an avoided allergen in more than half of its top-10 results and in every query. It does not remove all of them. In 24 of the full system's 300 results, spread over 10 queries, the judges found an avoided allergen. In all 24 the allergen is hidden in a packaged or prepared product whose ingredient line names the product but not the allergen, such as "1 can tomato soup" (wheat) or "1 (10 1/2 ounce) can cream of chicken soup" (soy); see [Limitations](#limitations).

The lexicon violation rate of 0.000 is not an independent safety measure. It is computed with the same lexicon the filter uses, so it cannot see any allergen the lexicon misses; it shows only that the filter removes every recipe the lexicon tags. The judge-detected rate is the number to rely on.

#### Relevance

| System | P@5 | Strict P@5 | nDCG@10 |
| --- | ---: | ---: | ---: |
| BM25 baseline | 0.447 | 0.193 | 0.359 |
| Full system (alpha = 0.5) | **0.913** | **0.553** | **0.807** |

The full system is better on every relevance metric. Under a two-sided paired t-test over the 30 queries, the differences in nDCG@10 and P@5 are significant (p < 0.001 for both).

Because a recipe containing an avoided allergen is graded 0, much of this gain comes from the allergen filter itself rather than from pantry-coverage ranking. The alpha = 1 run of the sweep is plain BM25 order applied after the filter, so it separates the two effects:

| Step | P@5 | Strict P@5 | nDCG@10 |
| --- | ---: | ---: | ---: |
| BM25 baseline | 0.447 | 0.193 | 0.359 |
| + allergen filter (alpha = 1) | 0.940 | 0.387 | 0.756 |
| + pantry-coverage ranking (alpha = 0.5) | 0.913 | 0.553 | 0.807 |

On nDCG@10, the filter accounts for 0.397 of the 0.448 gain and coverage ranking for the remaining 0.051. Coverage ranking matters most for Strict P@5, the share of recipes the user can make now, which rises from 0.387 to 0.553. It has costs: P@5 falls from 0.940 to 0.913, and the judge-detected violation rate rises from 0.047 to 0.080. The step from alpha = 1 to alpha = 0.5 was not tested for significance.

#### Alpha sweep

| alpha | P@5 | Strict P@5 | nDCG@10 | Judge-detected violation rate |
| ---: | ---: | ---: | ---: | ---: |
| 0.00 | 0.933 | 0.607 | 0.828 | 0.077 |
| 0.25 | 0.920 | 0.600 | 0.825 | 0.073 |
| 0.50 | 0.913 | 0.553 | 0.807 | 0.080 |
| 0.75 | 0.920 | 0.493 | 0.795 | 0.063 |
| 1.00 | 0.940 | 0.387 | 0.756 | 0.047 |

On these 30 queries, lower alpha (more weight on pantry coverage) scored higher on nDCG@10 and Strict P@5, with the best values at alpha = 0. P@5 stays between 0.913 and 0.940 at every alpha. The judge-detected violation rate is lowest at alpha = 1 (0.047) and between 0.063 and 0.080 elsewhere. The default stays at alpha = 0.5. It was fixed before the evaluation and was not tuned on these queries; choosing alpha from this sweep would select it on the test set, and the differences among alpha = 0, 0.25 and 0.5 are small and untested for significance. A held-out query set would be needed to tune it.

#### Label agreement

The author's blind labels for the 50-row spot-check sample, compared with the LLM labels:

| Measure | Value |
| --- | ---: |
| Rows compared | 50 |
| Exact agreement | pending |
| Cohen's kappa (unweighted) | pending |

The confusion matrix will be in `eval/agreement.md`.

## Limitations

- **Allergens hidden in packaged or prepared products are missed (main known weakness).** The lexicon matches what an ingredient line says, not what a named product contains. All 24 unsafe results the judges found in the full system's top 10 are of this kind:

  | Packaged or prepared product | Hidden allergen | Results |
  | --- | --- | ---: |
  | condensed tomato soup | wheat | 7 |
  | condensed cream soups (cream of chicken, mushroom, celery) | soy | 4 |
  | prepared mashed potatoes | dairy | 2 |
  | bottled ranch dressing | egg | 2 |
  | refrigerated or filled egg pasta (fresh angel hair, cheese ravioli) | egg | 2 |
  | dry soup and rice-and-sauce mixes (onion soup mix, beef-and-broccoli rice) | soy | 2 |
  | jarred gravy | wheat | 1 |
  | microwave rice pouch with soy lecithin | soy | 1 |
  | bouillon base with whey | dairy | 1 |
  | frozen meatballs | wheat | 1 |
  | plant-based sausage made from wheat gluten | wheat | 1 |

  Future work: add product-level entries to the lexicon (for example, condensed cream soups as wheat, dairy and soy), flag recipes that rely on packaged products the lexicon cannot verify instead of silently passing them, or look products up in an ingredient database such as Open Food Facts. Any such change should be measured on a new query set, because these 24 cases were found on the evaluation queries.
- **Allergen detection is lexicon-based and not medical-grade.** Beyond packaged products, it can miss brand names, unusual spellings and misspellings, and ingredients the lexicon does not list. Results must not replace reading ingredient labels.
- **Cross-contact and "may contain" warnings are not modeled.** Only ingredients named in the recipe text are considered.
- **The lexicon violation rate is not an independent check.** It is measured with the same lexicon the filter uses, so the full system's rate of 0 shows only that the filter is applied consistently. The judge-detected violation rate is the independent measure.
- **Title tagging over-flags.** A title that names an allergen the ingredients do not contain, for example as a serving suggestion or a comparison, removes the recipe even when the ingredients are safe. This is deliberate under the recall-first design.
- **The dataset is user-generated.** RecipeNLG recipes are scraped from the web and may have inappropriate or misleading titles, typos and incomplete ingredient lists. A recipe whose ingredient list omits an allergen cannot be caught unless the title names it.
- **The relevance labels are LLM-generated.** The judges' allergen calls for packaged products rely on the model's recollection of current US product labels, which can be wrong or out of date (for example, whether a bouillon base contains whey). Labelling every unsafe recipe 0 also ties the relevance metrics to the safety outcome. The author's blind spot-check covers 50 of the 692 rows.
- **Small, pooled evaluation.** 30 queries and pooled judgments over 6 rankings: recipes outside the pool are unjudged and count as non-relevant, and significance tests over 30 queries have limited power.
- **No retrieval tuning.** BM25 uses Pyserini's default parameters, and the corpus is a 200,000-recipe sample, not all of RecipeNLG.

## Project structure

```text
.gitignore               ignores data/, indexes/ contents, caches, env files and editor settings
README.md                this file
requirements.txt         pinned Python dependencies (Python 3.11)
prepare_data.py          samples RecipeNLG and writes the corpus and recipe records
build_index.py           builds the Lucene index with Pyserini
normalize.py             ingredient normalization, phrase splitting, free-of markers
allergens.py             compiled lexicon matching and recipe/title allergen tagging
allergen_lexicon.json    terms and exceptions for the 9 allergen keys
search.py                retrieval, allergen filtering, pantry coverage, scoring and CLI
app.py                   Streamlit web interface
make_queries.py          builds the blinded judging pool and holds the judging guidelines
evaluate.py              computes metrics, significance tests and the alpha sweep
spotcheck.py             draws the blind spot-check sample and scores label agreement
eval/queries.json        the 30 evaluation queries
eval/judgments_todo.csv  blinded judging sheet with 692 pooled documents
eval/rubric.txt          full relevance rubric used for the labels
eval/judgments.csv       relevance labels for the 692 pooled documents
eval/adjudication.csv    adjudicated allergen calls for 159 keyword-flagged rows
eval/label_history.csv   first-pass, recalibrated and final label of every pooled row
eval/results.md          evaluation report written by evaluate.py
eval/spotcheck.csv       50-row sample for the author's blind spot-check
tests/conftest.py        shared pytest fixtures
tests/test_normalize.py  normalization tests
tests/test_allergens.py  allergen tagging tests
tests/test_search.py     coverage, filtering and ranking tests
data/                    gitignored: raw/full_dataset.csv and processed/ outputs (.gitkeep only)
indexes/                 gitignored: recipes/ Lucene index (.gitkeep only)
```

## Dataset citation

Michał Bień, Michał Gilski, Martyna Maciejewska, Wojciech Taisner, Dawid Wisniewski, and Agnieszka Lawrynowicz. 2020. "RecipeNLG: A Cooking Recipes Dataset for Semi-Structured Text Generation." In *Proceedings of the 13th International Conference on Natural Language Generation (INLG 2020)*, pages 22–28. Association for Computational Linguistics. <https://aclanthology.org/2020.inlg-1.4/>

## AI assistance

Claude (Anthropic) was used for implementation help and to produce the relevance labels. LLM judges labelled all 692 pooled rows in blind batches under a single written rubric, and an LLM adjudicator re-decided 159 keyword-flagged allergen calls, as described under [Relevance judgments](#relevance-judgments). The author set the 0/1/2 grading scale, the detailed rubric in `eval/rubric.txt` was drafted with Claude, and the author labels a random 50-row sample blind to measure agreement with the LLM labels. The system design, data choices and evaluation design are the author's.

## Author

Pranav Palagummi (psp6), CS 410 Text Information Systems, Fall 2026, University of Illinois Urbana-Champaign.
