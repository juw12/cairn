"""The `cairn` command from any folder, without installing it: python Cairn-cli.py --root BRAIN task list"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from cairn.cli import main  # noqa: E402

sys.exit(main())
