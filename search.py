import json
from pathlib import Path

from pyserini.search.lucene import LuceneSearcher

indexdirec="indexes/recipes"
recf=Path("data/processed/recipes.jsonl")


def load_recipes():
    recs={}
    f =open(recf)
    for line in f:
        rec=json.loads(line)
        recs[rec["id"]] = rec
    f.close()
    return recs

def bm25_search(srchr, q, k):
    hits= srchr.search(q, k=k)
    res=[]
    for h in hits:
        res.append((h.docid, h.score))
    return res