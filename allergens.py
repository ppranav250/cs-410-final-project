from normalize import normalize_line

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

def remove_exceptions(txt, exceptions):
    pad=" " + txt + " "
    for e in exceptions:
        pad =pad.replace(" " + e + " ", " ")
    return pad.strip()


def tag_line(txt, lex, free_of):
    found = set()
    for allerg in lex:
        if allerg in free_of:
            continue
        check=txt
        if "exceptions" in lex[allerg]:
            check = remove_exceptions(txt, lex[allerg]["exceptions"])
        for t in lex[allerg]["terms"]:
            if contains_phrase(check, t):
                found.add(allerg)
                break
    return found

def tag_recipe(ingredients, lex):
    allergs=set()
    for line in ingredients:
        txt, free_of=normalize_line(line)
        found = tag_line(txt, lex, free_of)
        for a in found:
            allergs.add(a)
    return allergs