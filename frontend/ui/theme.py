"""Load the shared stylesheet used by the NiceGUI interface."""

from pathlib import Path

STYLE = Path(__file__).with_name("styles.css").read_text(encoding="utf-8")
