import re


def normalize_line(line):
    text = line.lower()
    text = re.sub(r"[^a-z ]", " ", text)
    words = text.split()
    return " ".join(words)