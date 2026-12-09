import subprocess
import sys
from pathlib import Path
corpdirec = Path("data/processed/corpus")
indexdirec = Path("indexes/recipes")
def main():
    if not corpdirec.exists():
        print("Missing", corpdirec, "- run prepare_data.py first")
        sys.exit(1)
    cmd = [
        sys.executable, "-m", "pyserini.index.lucene",
        "--collection", "JsonCollection",
        "--input", str(corpdirec),
        "--index", str(indexdirec),
        "--generator", "DefaultLuceneDocumentGenerator",
        "--threads", "4",
        "--storePositions",
        "--storeDocvectors",
        "--storeRaw",
    ]
    print("Building index...")
    res= subprocess.run(cmd)
    if res.returncode != 0:
        print("Indexing failed")
        sys.exit(1)

    print("Index saved to", indexdirec)


if __name__ == "__main__":
    main()