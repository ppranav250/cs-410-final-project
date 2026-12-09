"""Create and score a blind spot-check of the relevance judgments.

The relevance labels in eval/judgments.csv were produced by an LLM annotator.
To measure how far they can be trusted, a fixed random sample of the pooled
rows is labelled again by the author without seeing the LLM labels, and the
two label sets are compared.

  create  writes eval/spotcheck.csv: SAMPLE_SIZE rows drawn from
          eval/judgments_todo.csv with SAMPLE_SEED, relevance left blank.
          The sheet shows only the pantry, the allergens to avoid and the
          recipe's ingredients, the same fields the LLM annotator saw.
  score   compares the completed eval/spotcheck.csv with eval/judgments.csv
          and reports exact agreement, Cohen's kappa and the confusion
          matrix, and writes them to eval/agreement.md.

Usage:
  python spotcheck.py create [--force]
  python spotcheck.py score
"""

import argparse
import csv
import random
import sys
from pathlib import Path

from allergens import load_lexicon
from evaluate import MAX_LABEL, JudgmentError, markdown_table, read_judgments
from make_queries import QUERIES_PATH, RELEVANCE_GUIDELINES, QueryFileError, load_queries

BASE_DIR = Path(__file__).resolve().parent
POOL_PATH = BASE_DIR / "eval" / "judgments_todo.csv"
JUDGMENTS_PATH = BASE_DIR / "eval" / "judgments.csv"
SPOTCHECK_PATH = BASE_DIR / "eval" / "spotcheck.csv"
AGREEMENT_PATH = BASE_DIR / "eval" / "agreement.md"

SAMPLE_SIZE = 50
SAMPLE_SEED = 410
SPOTCHECK_COLUMNS = ["qid", "pantry", "avoid", "docid", "ingredients", "relevance"]
LABELS = list(range(MAX_LABEL + 1))


def read_pool(path):
    with open(path, newline="", encoding="utf-8-sig") as sheet:
        return list(csv.DictReader(sheet))


def sample_rows(pool_rows):
    """Return SAMPLE_SIZE rows drawn with SAMPLE_SEED, grouped by qid."""
    rng = random.Random(SAMPLE_SEED)
    sample = rng.sample(pool_rows, SAMPLE_SIZE)
    query_order = {}
    for row in pool_rows:
        query_order.setdefault(row["qid"], len(query_order))
    return sorted(sample, key=lambda row: query_order[row["qid"]])


def has_labels(path):
    for row in read_pool(path):
        if row.get("relevance", "").strip() != "":
            return True
    return False


def create(force):
    if SPOTCHECK_PATH.exists() and has_labels(SPOTCHECK_PATH) and not force:
        sys.exit(
            f"{SPOTCHECK_PATH} already contains labels. Use --force to overwrite it."
        )
    sample = sample_rows(read_pool(POOL_PATH))
    with open(SPOTCHECK_PATH, "w", newline="", encoding="utf-8-sig") as sheet:
        writer = csv.writer(sheet)
        writer.writerow(SPOTCHECK_COLUMNS)
        for row in sample:
            values = []
            for column in SPOTCHECK_COLUMNS[:-1]:
                values.append(row[column])
            values.append("")
            writer.writerow(values)

    query_count = len({row["qid"] for row in sample})
    print(f"Wrote {len(sample)} rows from {query_count} queries to {SPOTCHECK_PATH}")
    print()
    print(RELEVANCE_GUIDELINES)


def cohens_kappa(pairs):
    """Return Cohen's kappa for (first, second) label pairs, or None if undefined."""
    total = len(pairs)
    observed = 0
    first_counts = dict.fromkeys(LABELS, 0)
    second_counts = dict.fromkeys(LABELS, 0)
    for first, second in pairs:
        if first == second:
            observed += 1
        first_counts[first] += 1
        second_counts[second] += 1

    observed_agreement = observed / total
    expected_agreement = 0.0
    for label in LABELS:
        expected_agreement += (first_counts[label] / total) * (second_counts[label] / total)
    if expected_agreement == 1.0:
        return None
    return (observed_agreement - expected_agreement) / (1.0 - expected_agreement)


def confusion_matrix(pairs):
    matrix = {}
    for author_label in LABELS:
        matrix[author_label] = dict.fromkeys(LABELS, 0)
    for author_label, llm_label in pairs:
        matrix[author_label][llm_label] += 1
    return matrix


def paired_labels(author_judgments, llm_judgments):
    pairs = []
    missing = []
    for qid in sorted(author_judgments):
        for docid, author_label in sorted(author_judgments[qid].items()):
            llm_label = llm_judgments.get(qid, {}).get(docid)
            if llm_label is None:
                missing.append(f"{qid} {docid}")
                continue
            pairs.append((author_label, llm_label))
    if missing:
        raise JudgmentError(
            f"{len(missing)} spot-check row(s) have no label in {JUDGMENTS_PATH}: "
            + ", ".join(missing)
        )
    return pairs


def build_report(pairs, agreement, kappa, matrix):
    header = ["Author \\ LLM"]
    for label in LABELS:
        header.append(str(label))
    header.append("Total")
    rows = []
    for author_label in LABELS:
        row = [str(author_label)]
        row_total = 0
        for llm_label in LABELS:
            row.append(str(matrix[author_label][llm_label]))
            row_total += matrix[author_label][llm_label]
        row.append(str(row_total))
        rows.append(row)

    kappa_text = "undefined" if kappa is None else f"{kappa:.3f}"
    lines = [
        "# Spot-check agreement",
        "",
        f"{len(pairs)} pooled rows sampled at random (seed {SAMPLE_SEED}) and labelled "
        "blind by the author, compared with the LLM labels in eval/judgments.csv.",
        "",
        markdown_table(["Measure", "Value"], [
            ["Rows compared", str(len(pairs))],
            ["Exact agreement", f"{agreement:.3f}"],
            ["Cohen's kappa (unweighted)", kappa_text],
        ]),
        "",
        "Confusion matrix (rows: author label, columns: LLM label):",
        "",
        markdown_table(header, rows),
        "",
    ]
    return "\n".join(lines)


def score():
    if not SPOTCHECK_PATH.exists():
        sys.exit(f"{SPOTCHECK_PATH} not found. Run: python spotcheck.py create")
    try:
        queries = load_queries(load_lexicon(), QUERIES_PATH)
    except QueryFileError as error:
        sys.exit(str(error))
    query_ids = []
    for query in queries:
        query_ids.append(query["qid"])

    try:
        llm_judgments = read_judgments(JUDGMENTS_PATH, query_ids)
        author_judgments = read_judgments(SPOTCHECK_PATH, query_ids, require_every_query=False)
        pairs = paired_labels(author_judgments, llm_judgments)
    except JudgmentError as error:
        sys.exit(str(error))
    if len(pairs) != SAMPLE_SIZE:
        print(
            f"Warning: {len(pairs)} labelled spot-check rows, expected {SAMPLE_SIZE}.",
            file=sys.stderr,
        )

    matches = 0
    for author_label, llm_label in pairs:
        if author_label == llm_label:
            matches += 1
    agreement = matches / len(pairs)
    kappa = cohens_kappa(pairs)
    report = build_report(pairs, agreement, kappa, confusion_matrix(pairs))
    AGREEMENT_PATH.write_text(report, encoding="utf-8")
    print(report)
    print(f"Wrote {AGREEMENT_PATH}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    create_parser = commands.add_parser("create", help="write the blank spot-check sheet")
    create_parser.add_argument(
        "--force", action="store_true", help="overwrite a sheet that already has labels"
    )
    commands.add_parser("score", help="compare the spot-check labels with the LLM labels")
    args = parser.parse_args()

    if args.command == "create":
        create(args.force)
    else:
        score()


if __name__ == "__main__":
    main()
