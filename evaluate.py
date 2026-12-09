"""Evaluate the BM25 baseline and the full system against relevance judgments.

Reads the completed judgment sheet (the sheet written by make_queries.py with
every relevance cell filled in with 0, 1 or 2), runs every system on the
queries in eval/queries.json and reports:

  P@5           share of the top 5 results judged relevant. ranx precision
                counts relevance >= 1 as relevant.
  Strict P@5    share of the top 5 results labelled 2 (ranx "precision@5-l2").
  nDCG@10       graded nDCG over the top 10, with the relevance label (0, 1
                or 2) as the gain (ranx "ndcg", Jarvelin and Kekalainen).
  Graded-0      share of all returned top-10 results labelled 0, which the
                rubric reserves for recipes unrelated to the pantry or
                containing an avoided allergen; the number of queries with at
                least one such result is reported alongside. Unlike the
                violation rate, it does not depend on the allergen lexicon.
  Violation     share of all returned top-10 results whose ingredient lines
                (allergens.tag_recipe) contain an allergen the query avoids,
                micro-averaged over every returned result; the number of
                queries with at least one such result is reported alongside.
  Judged@10     share of all returned top-10 results that have a judgment.
                Unjudged results count as non-relevant, so a low value means
                the scores are biased against that system by pooling.

Systems: the BM25 baseline, the full system at alpha = 0.5 and an alpha sweep
of the full system over SWEEP_ALPHAS. The baseline and the full system are
compared with a two-sided paired Student's t-test over the queries.

The sheet may have been saved by a spreadsheet program: a byte order mark,
CRLF line endings, Windows-1252 encoding, semicolon delimiters, padded or
capitalized headers, blank rows and labels such as "2.0" are all accepted.

Usage:
  python evaluate.py [--judgments eval/judgments.csv] [--queries eval/queries.json]
                     [--output eval/results.md]
"""

import argparse
import csv
import io
import math
import sys
import warnings
from pathlib import Path

from numba.core.errors import NumbaTypeSafetyWarning
from ranx import Qrels, Run, compare, evaluate

from allergens import load_lexicon, tag_recipe
from make_queries import (
    FULL_SYSTEM_ALPHA,
    QUERIES_PATH,
    SWEEP_ALPHAS,
    QueryFileError,
    baseline_ranking,
    load_queries,
    open_searcher,
    pool_documents,
    sweep_rankings,
)
from search import load_recipes

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_JUDGMENTS = BASE_DIR / "eval" / "judgments.csv"
DEFAULT_OUTPUT = BASE_DIR / "eval" / "results.md"

REQUIRED_COLUMNS = ["qid", "docid", "relevance"]
MAX_LABEL = 2

BASELINE_NAME = "BM25 baseline"
FULL_SYSTEM_NAME = f"Full system (alpha={FULL_SYSTEM_ALPHA})"

RANX_METRICS = {
    "P@5": "precision@5",
    "Strict P@5": "precision@5-l2",
    "nDCG@10": "ndcg@10",
}
SIGNIFICANCE_METRICS = ["nDCG@10", "P@5"]
TABLE_HEADER = [
    "P@5", "Strict P@5", "nDCG@10", "Graded-0 rate", "Queries graded 0",
    "Violation rate", "Queries with violation", "Judged@10",
]

METRIC_DESCRIPTIONS = [
    "P@5: share of the top 5 results judged relevant; ranx precision counts relevance >= 1 as relevant.",
    "Strict P@5: share of the top 5 results labelled 2.",
    "nDCG@10: graded nDCG over the top 10 with the relevance label (0, 1 or 2) as the gain.",
    "Graded-0 rate: share of all returned top-10 results labelled 0 (unrelated to the pantry "
    "or containing an avoided allergen); it does not depend on the allergen lexicon.",
    "Queries graded 0: number of queries with at least one result labelled 0 in the top 10.",
    "Violation rate: share of all returned top-10 results whose ingredient lines contain an "
    "avoided allergen (allergens.tag_recipe), micro-averaged over every returned result.",
    "Queries with violation: number of queries with at least one such result in the top 10.",
    "Judged@10: share of all returned top-10 results that have a judgment; unjudged results "
    "count as non-relevant, so low values signal pooling bias.",
]

VIOLATION_CAVEAT = (
    "The violation rate uses the same allergen lexicon as the system's filter, so the full "
    "system's 0 reflects consistency rather than independent verification. The relevance "
    "judgments were made without the lexicon and grade any recipe with an avoided allergen 0, "
    "so the graded-0 rate is the independent measure."
)


class JudgmentError(Exception):
    pass


def read_sheet_text(path):
    """Return the sheet's text, decoded as UTF-8 or, failing that, Windows-1252."""
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        raise JudgmentError(
            f"{path} not found. Run make_queries.py to create eval/judgments_todo.csv, "
            f"fill in the relevance column and save the completed copy as {path}."
        ) from None
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        pass
    try:
        return raw.decode("cp1252")
    except UnicodeDecodeError:
        raise JudgmentError(
            f"{path} is not valid UTF-8 or Windows-1252 text. "
            "Re-export the sheet from your spreadsheet program as \"CSV UTF-8\"."
        ) from None


def detect_delimiter(text):
    """Return the delimiter used in the header line: a comma, semicolon or tab."""
    header_line = text.splitlines()[0]
    try:
        return csv.Sniffer().sniff(header_line, delimiters=",;\t").delimiter
    except csv.Error:
        return ","


def parse_label(text):
    """Return the whole-number label 0, 1 or 2 written in text, or None.

    Surrounding spaces and a zero fraction, as in " 1 " or "2.0", are
    accepted.
    """
    try:
        value = float(text.strip())
    except ValueError:
        return None
    if not math.isfinite(value) or not value.is_integer():
        return None
    if not 0 <= value <= MAX_LABEL:
        return None
    return int(value)


def cell(row, index):
    if index < len(row):
        return row[index].strip()
    return ""


def read_judgments(path, query_ids, require_every_query=True):
    """Read and validate a judgment sheet.

    Returns a dict qid -> {docid: label}. Raises JudgmentError listing every
    problem found: missing columns, blank or invalid labels, blank ids,
    unknown or duplicated (qid, docid) pairs and, when require_every_query is
    true, queries with no judgments. Rows whose cells are all blank are
    skipped.
    """
    text = read_sheet_text(path)
    if text.strip() == "":
        raise JudgmentError(f"{path} is empty.")

    delimiter = detect_delimiter(text)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    header = []
    for name in next(reader):
        header.append(name.strip().lower())

    missing_columns = []
    for column in REQUIRED_COLUMNS:
        if column not in header:
            missing_columns.append(column)
    if missing_columns:
        raise JudgmentError(
            f"{path}: missing columns: {', '.join(missing_columns)}. Expected a "
            f"comma-separated file with the header written by make_queries.py; "
            f"found header {header}."
        )
    qid_index = header.index("qid")
    docid_index = header.index("docid")
    label_index = header.index("relevance")

    problems = []
    judgments = {}
    for row in reader:
        if all(value.strip() == "" for value in row):
            continue
        qid = cell(row, qid_index)
        docid = cell(row, docid_index)
        label_text = cell(row, label_index)
        where = f"line {reader.line_num} (qid={qid or '?'}, docid={docid or '?'})"

        if qid == "" or docid == "":
            problems.append(f"{where}: missing qid or docid")
            continue
        if qid not in query_ids:
            problems.append(f"{where}: qid not in the query file")
            continue
        if label_text == "":
            problems.append(f"{where}: missing relevance label")
            continue
        label = parse_label(label_text)
        if label is None:
            problems.append(f"{where}: invalid relevance label {label_text!r}, expected 0, 1 or 2")
            continue

        query_judgments = judgments.setdefault(qid, {})
        if docid in query_judgments:
            problems.append(f"{where}: duplicate judgment for this qid and docid")
            continue
        query_judgments[docid] = label

    if require_every_query:
        for qid in query_ids:
            if qid not in judgments:
                problems.append(f"qid={qid}: no judgments")

    if problems:
        raise JudgmentError(f"{path}: {len(problems)} problem(s):\n  " + "\n  ".join(problems))
    return judgments


def pool_mismatches(judgments, pools):
    """List differences between the judged documents and the current pool.

    Returns warning lines for documents judged but no longer pooled and for
    pooled documents without a judgment, grouped by query.
    """
    lines = []
    for qid, pooled in pools.items():
        judged = set(judgments.get(qid, {}))
        not_pooled = sorted(judged - set(pooled))
        not_judged = sorted(set(pooled) - judged)
        if not_pooled:
            lines.append(f"{qid}: judged but not in the current pool: {', '.join(not_pooled)}")
        if not_judged:
            lines.append(f"{qid}: pooled but not judged: {', '.join(not_judged)}")
    return lines


def rankings_to_run(rankings, name):
    """Convert ranked docid lists to a ranx Run.

    Scores are derived from rank positions so that ranx keeps each system's
    exact order, including results that tie on their original score.
    """
    run_dict = {}
    for qid, docids in rankings.items():
        scores = {}
        for position, docid in enumerate(docids):
            scores[docid] = float(len(docids) - position)
        run_dict[qid] = scores
    return Run.from_dict(run_dict, name=name)


class AllergenTagger:
    def __init__(self, recipes, lexicon):
        self.recipes = recipes
        self.lexicon = lexicon
        self.cache = {}

    def allergens(self, docid):
        if docid not in self.cache:
            self.cache[docid] = tag_recipe(self.recipes[docid]["ingredients"], self.lexicon)
        return self.cache[docid]


def score_system(rankings, queries, judgments, qrels, tagger):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", NumbaTypeSafetyWarning)
        ranx_scores = evaluate(qrels, rankings_to_run(rankings, "system"),
                               list(RANX_METRICS.values()))

    scores = {}
    for column, metric in RANX_METRICS.items():
        scores[column] = float(ranx_scores[metric])

    returned = 0
    violating = 0
    judged = 0
    graded_zero = 0
    queries_with_violation = 0
    queries_graded_zero = 0
    for query in queries:
        qid = query["qid"]
        avoid = set(query["avoid"])
        query_has_violation = False
        query_has_zero = False
        for docid in rankings[qid]:
            returned += 1
            if tagger.allergens(docid) & avoid:
                violating += 1
                query_has_violation = True
            if docid in judgments[qid]:
                judged += 1
                if judgments[qid][docid] == 0:
                    graded_zero += 1
                    query_has_zero = True
        if query_has_violation:
            queries_with_violation += 1
        if query_has_zero:
            queries_graded_zero += 1

    scores["Graded-0 rate"] = graded_zero / returned if returned else 0.0
    scores["Queries graded 0"] = queries_graded_zero
    scores["Violation rate"] = violating / returned if returned else 0.0
    scores["Queries with violation"] = queries_with_violation
    scores["Judged@10"] = judged / returned if returned else 0.0
    return scores


def significance(qrels, baseline_rankings, full_rankings):
    """Return a dict metric column -> p-value of a paired t-test, baseline vs full system."""
    metrics = []
    for column in SIGNIFICANCE_METRICS:
        metrics.append(RANX_METRICS[column])
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", NumbaTypeSafetyWarning)
        warnings.simplefilter("ignore", RuntimeWarning)
        report = compare(
            qrels,
            runs=[rankings_to_run(baseline_rankings, BASELINE_NAME),
                  rankings_to_run(full_rankings, FULL_SYSTEM_NAME)],
            metrics=metrics,
            stat_test="student",
        )
    comparison = report.comparisons[(BASELINE_NAME, FULL_SYSTEM_NAME)]
    p_values = {}
    for column in SIGNIFICANCE_METRICS:
        p_values[column] = float(comparison[RANX_METRICS[column]]["p_value"])
    return p_values


def format_value(value):
    if isinstance(value, int):
        return str(value)
    return f"{value:.3f}"


def format_p_value(value):
    if math.isnan(value):
        return "n/a"
    if value < 0.001:
        return "< 0.001"
    return f"{value:.3f}"


def markdown_table(header, rows):
    lines = []
    lines.append("| " + " | ".join(header) + " |")
    alignment = ["---"] + ["---:"] * (len(header) - 1)
    lines.append("| " + " | ".join(alignment) + " |")
    for row in rows:
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def scores_table(first_column, named_scores):
    rows = []
    for name, scores in named_scores:
        row = [name]
        for column in TABLE_HEADER:
            row.append(format_value(scores[column]))
        rows.append(row)
    return markdown_table([first_column] + TABLE_HEADER, rows)


def significance_table(baseline_scores, full_scores, p_values):
    rows = []
    for column in SIGNIFICANCE_METRICS:
        rows.append([
            column,
            format_value(baseline_scores[column]),
            format_value(full_scores[column]),
            format_p_value(p_values[column]),
        ])
    return markdown_table(["Metric", BASELINE_NAME, FULL_SYSTEM_NAME, "p-value"], rows)


def build_report(main_table, test_table, sweep_table, query_count, judged_count):
    sections = [
        "# Evaluation results",
        "",
        f"Queries: {query_count}",
        f"Judged documents: {judged_count}",
        "",
        "## Baseline vs full system",
        "",
        main_table,
        "",
        "## Significance",
        "",
        f"Two-sided paired Student's t-test over the {query_count} queries (ranx compare).",
        "",
        test_table,
        "",
        "## Alpha sweep",
        "",
        "score = alpha * normalized BM25 + (1 - alpha) * pantry coverage, after allergen filtering.",
        "",
        sweep_table,
        "",
        "## Metrics",
        "",
    ]
    for description in METRIC_DESCRIPTIONS:
        sections.append(f"- {description}")
    sections.append("")
    sections.append(VIOLATION_CAVEAT)
    return "\n".join(sections) + "\n"


def main():
    parser = argparse.ArgumentParser(
        description="Score the baseline, the full system and an alpha sweep against relevance judgments."
    )
    parser.add_argument("--judgments", type=Path, default=DEFAULT_JUDGMENTS,
                        help="completed judgment sheet (CSV)")
    parser.add_argument("--queries", type=Path, default=QUERIES_PATH,
                        help="JSON file of evaluation queries")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT,
                        help="Markdown file to write the results to")
    args = parser.parse_args()

    lexicon = load_lexicon()
    try:
        queries = load_queries(lexicon, args.queries)
    except QueryFileError as error:
        raise SystemExit(str(error)) from None
    query_ids = []
    for query in queries:
        query_ids.append(query["qid"])

    try:
        judgments = read_judgments(args.judgments, query_ids)
    except JudgmentError as error:
        raise SystemExit(str(error)) from None

    judged_count = 0
    for query_judgments in judgments.values():
        judged_count += len(query_judgments)
    qrels = Qrels.from_dict(judgments)

    recipes = load_recipes()
    searcher = open_searcher()
    tagger = AllergenTagger(recipes, lexicon)

    baseline_rankings = {}
    rankings_by_alpha = {}
    for alpha in SWEEP_ALPHAS:
        rankings_by_alpha[alpha] = {}
    pools = {}
    for query in queries:
        qid = query["qid"]
        baseline_rankings[qid] = baseline_ranking(searcher, query["pantry"])
        query_sweep = sweep_rankings(searcher, recipes, lexicon, query)
        for alpha, docids in query_sweep.items():
            rankings_by_alpha[alpha][qid] = docids
        pools[qid] = pool_documents(qid, baseline_rankings[qid], query_sweep)

    mismatches = pool_mismatches(judgments, pools)
    if mismatches:
        print("Warning: the judgment sheet does not match the current pool:", file=sys.stderr)
        for line in mismatches:
            print(f"  {line}", file=sys.stderr)

    full_rankings = rankings_by_alpha[FULL_SYSTEM_ALPHA]
    baseline_scores = score_system(baseline_rankings, queries, judgments, qrels, tagger)
    full_scores = score_system(full_rankings, queries, judgments, qrels, tagger)
    p_values = significance(qrels, baseline_rankings, full_rankings)

    sweep_scores = []
    for alpha in SWEEP_ALPHAS:
        scores = score_system(rankings_by_alpha[alpha], queries, judgments, qrels, tagger)
        sweep_scores.append((f"{alpha:.2f}", scores))

    main_table = scores_table("System", [
        (BASELINE_NAME, baseline_scores),
        (FULL_SYSTEM_NAME, full_scores),
    ])
    test_table = significance_table(baseline_scores, full_scores, p_values)
    sweep_table = scores_table("alpha", sweep_scores)
    report = build_report(main_table, test_table, sweep_table, len(queries), judged_count)

    print(report)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as report_file:
        report_file.write(report)
    print(f"Wrote {args.output}")


if __name__ == "__main__":
    main()
