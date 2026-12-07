"""Write the shipped SKILL.md next to the programs: python write_skill.py <target file>."""
import sys
from pathlib import Path

from ex_stat import skill

Path(sys.argv[1]).write_text(skill.SKILL_MD, encoding="utf-8", newline="\n")
