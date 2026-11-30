# SPDX-License-Identifier: AGPL-3.0-or-later

"""PyGlossary reader for the Beolingus/Ding German-English text export."""

from __future__ import annotations

import html
import re
from typing import TYPE_CHECKING

from pyglossary.compress import compressionOpen, stdCompressions

if TYPE_CHECKING:
    from collections.abc import Iterator

    from pyglossary.stubs.glossary_types import EntryType, ReaderGlossaryType

enable = True
lname = "beolingus"
name = "Beolingus"
description = "Beolingus/Ding German-English dictionary"
extensions = (".txt",)
extensionCreate = ""
singleFile = True
kind = "text"
website = (
    "https://dict.tu-chemnitz.de/index.html.en",
    "Beolingus",
)


class Reader:
    """Read Beolingus rows, retaining their aligned translation groups."""

    useByteProgress = False
    compressions = stdCompressions

    def __init__(self, glos: ReaderGlossaryType) -> None:
        self._glos = glos
        self._filename = ""

    def open(self, filename: str) -> None:
        self._filename = filename
        self._glos.sourceLangName = "German"
        self._glos.targetLangName = "English"
        self._glos.setDefaultDefiFormat("h")

    def close(self) -> None:
        pass

    @staticmethod
    def _terms(group: str) -> list[str]:
        terms = []
        for term in group.split(";"):
            term = term.strip()
            # Beolingus annotates some headwords with grammatical notes. Keep
            # those in the definition, but don't make them part of the lookup key.
            key = re.sub(r"\s*[\[{].*?[\]}]\s*$", "", term).strip()
            if key and key not in terms:
                terms.append(key)
        return terms

    def __iter__(self) -> Iterator[EntryType]:
        with compressionOpen(self._filename, mode="rt", encoding="utf-8") as source:
            for line in source:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                sides = line.split("::")
                if len(sides) != 2:
                    continue
                german_groups = sides[0].split("|")
                english_groups = sides[1].split("|")
                if len(german_groups) != len(english_groups):
                    continue

                for german, english in zip(german_groups, english_groups):
                    german = german.strip()
                    english = english.strip()
                    terms = list(dict.fromkeys(
                        self._terms(german) + self._terms(english)
                    ))
                    if not terms:
                        continue
                    definition = (
                        f"<b>German:</b> {html.escape(german)}<br>"
                        f"<b>English:</b> {html.escape(english)}"
                    )
                    yield self._glos.newEntry(terms, definition, defiFormat="h")
