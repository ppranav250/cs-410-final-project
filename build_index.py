#import subprocess and sys


#we will keep the corpus and index ditrocties as parth setup
#build executable, and run subprocess to save index
#import subprocess and sys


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
    print("building indeex...")
    res= subprocess.run(cmd)
    if res.returncode != 0:
        print("Indexing failed")
        sys.exit(1)

    print("ind saved to", indexdirec)


if __name__ == "__main__":
    main()