import argparse
import ast
import json
import sys
from pathlib import Path
import pandas as pd
rawf = Path("data/raw/full_dataset.csv")
outdirec = Path("data/processed")
corpdirec = outdirec / "corpus"


def parse_list(val):
    if not isinstance(val, str):
        return[]
    try:
        stuff =ast.literal_eval(val)
    except (ValueError, SyntaxError):
        return []
    if not isinstance(stuff, list):
        return []
    res= []
    for item in stuff:
        txt =str(item).strip()
        if txt != "":
            res.append(txt)
    return res
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--n", type=int, default=200000)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if not rawf.exists():
        print("missing", rawf)
        sys.exit(1)
    print("laoding csv..")
    cols = ["title", "ingredients", "directions", "link", "NER"]
    df = pd.read_csv(rawf, usecols=cols)
    df = df.dropna(subset=["title", "ingredients"])
    df = df.drop_duplicates(subset=["title", "ingredients"])
    samplesize=args.n
    if samplesize> len(df):
        samplesize=len(df)
    df = df.sample(n=samplesize,random_state= args.seed)

    corpdirec.mkdir(parents=True, exist_ok=True)
    corpf = open(corpdirec / "recipes.jsonl", "w")
    fullf = open(outdirec / "recipes.jsonl", "w")
    count=0
    for i, row in df.iterrows():
        ingreds = parse_list(row["ingredients"])
        if len(ingreds) == 0:
            continue

        docid= "r" + str(count).zfill(6)
        title = str(row["title"]).strip()
        corprec = {
            "id": docid,
            "contents": title + "\n" + "\n".join(ingreds),
        }
        corpf.write(json.dumps(corprec) + "\n")

        fullrec = {
            "id": docid,
            "title": title,
            "ingredients": ingreds,
            "ner": parse_list(row["NER"]),
            "directions": parse_list(row["directions"]),
            "link": str(row["link"]),
        }
        fullf.write(json.dumps(fullrec) + "\n")

        count = count+ 1
    corpf.close()
    fullf.close()
    print("Wrote", count, "recipes to", outdirec)

if __name__ == "__main__":
    main()