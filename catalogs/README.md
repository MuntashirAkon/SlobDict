# Default dictionary catalog

`default.json` is the initial catalog source added for new SlobDict profiles.

## Curation rules

- Include dictionaries that are useful as standalone lookup resources. Prefer
  substantial, maintained dictionaries over collections with sparse entries.
- Check the license of the specific dictionary release.
- Preserve attribution and a link to the license in each entry's `copyright`
  value. That field supports Pango markup, so links can be included.
- Prefer native SLOB downloads. Record the exact download size and SHA-512 from
  the publisher's catalog or release metadata.
- Give IDs stable values that remain unique across every catalog. Prefixing an
  upstream project name (for example, `freedict:`) helps avoid collisions.
- Increment the catalog's integer `version` whenever its contents change.
  Increment an entry's integer `version` when its downloadable dictionary
  changes. Date-based upstream versions can use `YYYYMMDD`.
- Refresh JMdict and JMnedict snapshots at least monthly to meet EDRDG's data
  licence update condition.

## Current sources

- FreeDict release metadata: <https://freedict.org/freedict-database.json>
- FreeDict per-dictionary licensing guidance: <https://freedict.org/documentation/>
- WikDict data and license information: <https://www.wikdict.com/page/download>
- Princeton WordNet downloads: <https://wordnet.princeton.edu/>
- Princeton WordNet license: <https://wordnet.princeton.edu/license-and-commercial-use>
- Émile Littré StarDict package: <https://packages.debian.org/sid/stardict-xmlittre>
- Dictionnaire de l’Académie française, 8e edition: <https://www.ebooksgratuits.com/details.php?book=1609>
- Dictionnaire de l’Académie française source and public-domain status: <https://polyglotte.tuxfamily.org/doku.php?id=donnees:af1935>
- Dicionário Aberto downloads and license: <https://dicionario-aberto.net/recursos>
- CC-KEDICT Korean-English source and license: <https://github.com/mhagiwara/cc-kedict>
- Folkets lexikon Swedish-English and English-Swedish downloads and license: <https://folkets-lexikon.csc.kth.se/folkets/om.en.html>
- Beolingus German-English text export: <https://ftp.tu-chemnitz.de/pub/Local/urz/ding/de-en-devel/>
- Beolingus license: <https://ftp.tu-chemnitz.de/pub/Local/urz/ding/de-en-devel/COPYING>
