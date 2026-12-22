import sys
from pathlib import Path

# Let tests import the package and scripts without installing anything.
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
