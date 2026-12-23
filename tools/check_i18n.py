"""Prueft, dass jeder T("...")-Text in en.json steht und dort nichts Ueberfluessiges."""
import ast
import json
import sys
from pathlib import Path

pkg = Path(__file__).resolve().parent.parent / "densha_bridge"
used = set()
for f in pkg.glob("*.py"):
    for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "T":
            if isinstance(node.args[0], ast.Constant):
                used.add(node.args[0].value)
            elif f.name != "i18n.py":
                sys.exit(f"{f.name}:{node.lineno}: T() needs a literal")
have = set(json.loads((pkg / "en.json").read_text(encoding="utf-8")))
for text in sorted(used - have):
    print("missing:", repr(text))
for text in sorted(have - used):
    print("unused: ", repr(text))
sys.exit(bool(used ^ have))
