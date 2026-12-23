"""Oberflaechentexte: Deutsch ist die Quelle, Englisch steht in en.json."""
import json
from pathlib import Path

LANGS = {"de": "Deutsch", "en": "English"}
_EN = json.loads(Path(__file__).with_name("en.json").read_text(encoding="utf-8"))
_lang = "de"


def set_lang(code):
    global _lang
    _lang = code if code in LANGS else "en"


def T(text, **values):
    if _lang == "en":
        text = _EN.get(text, text)
    return text.format(**values) if values else text
