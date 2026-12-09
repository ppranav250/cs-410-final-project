import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from allergens import load_lexicon  # noqa: E402


@pytest.fixture(scope="session")
def lexicon():
    return load_lexicon()
