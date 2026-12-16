"""Desktop entry point for AutoSpydy v2.0."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from autospydy.app.application import AutoSpydyApplication
from autospydy.gui.main_window import MainWindow


def main() -> None:
    app = AutoSpydyApplication(root_dir=ROOT)
    win = MainWindow(app)
    win.run()


if __name__ == "__main__":
    main()
