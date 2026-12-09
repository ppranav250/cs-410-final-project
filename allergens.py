import json
from pathlib import Path

lexf = Path("allergen_lexicon.json")
def load_lexicon():
    f=open(lexf)
    lex=json.load(f)
    f.close()
    return lex

def contains_phrase(txt, phr):
    pad =" " + txt + " "
    return (" " + phr + " ") in pad

def tag_line(txt, lex):
    found = set()
    for allerg in lex:
        for t in lex[allerg]["terms"]:
            if contains_phrase(txt, t):
                found.add(allerg)
                break
    return found