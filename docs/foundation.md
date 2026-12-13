# Mao Research Lab Foundation / 史料底座

Additive local-first foundation. It does not replace or regenerate the v1.1
parser, graph, checkpoints, decision cases or Pages. The existing graph is
a legacy research index, not a verified occurrence-level fact database.

## Reproduce

Requires Python 3.10+ with SQLite FTS5 trigram support (SQLite 3.34+).
Keep both legally obtained EPUBs outside the repository or under .local/.
No model calls, API keys or network access are needed for the importer.

    python foundation.py --chronology "/path/毛泽东年谱全九卷.epub" --works "/path/毛泽东选集(1-5卷) .epub"
    python -m unittest discover -s tests -v

For a second independent audit, install lxml locally, then run:

    python benchmarks/verify_corpus.py --chronology "/path/毛泽东年谱全九卷.epub" --works "/path/毛泽东选集(1-5卷) .epub" --db .local/corpus.sqlite

Compare the import report with benchmarks/foundation-baseline.json only
when both EPUB hashes match. Rebuild using a new output path to test
reproducibility. On the tested environment two full builds had identical
SQLite SHA-256; byte identity across SQLite/Python versions is not promised.
The independent scanner compares ordered physical files and hashes, each
paragraph locator and text, and the complete candidate locator list.

## Storage and provenance

- source: archive SHA-256, corpus kind, archive member count.
- file: OPF spine order, physical path, file SHA-256.
- nav: NCX title, target, fragment, volume.
- paragraph: all p elements in spine order, text, serialized XML and stable ID.
- link: paragraph-local anchor/href records, including footnote references.
- entry: every chronology candidate (calibre5 paragraph with kindle-cn-bold);
  raw date, chapter year, volume, exact date where supported, relative link,
  explicit normalization status.
- entry_paragraph: entry start and continuation paragraphs.
- search: local FTS5 trigram index (queries of at least three characters).

IDs use the exact archive SHA-256, physical path, and zero-based p ordinal.
They are stable for repeated imports of the same edition, not guaranteed
across repackaged or edited EPUBs. The original archive remains canonical;
serialized XML is not byte-for-byte original markup. Source texts, databases,
full text exports and full NCX contents must stay local. Only code, synthetic
fixtures, aggregate counts and hashes are proposed for public release.

## Measured baseline

Two local EPUBs: 383 spine items, 29,200 paragraphs, 16,136 candidate
chronology markers (5,657 same-day markers), 217 numbered works TOC nodes.
The older README reported 12,271 entries. The difference is 3,865
candidate markers. Candidates are not independently adjudicated events.
The exact-date subset has 9,186 direct and 5,656 inherited dates; 1,294
markers remain without exact dates, including one unresolved relative date.
Do not treat these structural metrics as date or history accuracy.

## Scope and limitations

The importer handles the supplied EPUB 2 NCX/XML structures, not arbitrary
EPUBs. It does not yet normalize all periods, ranges, lists or fuzzy dates;
retain raw values and use the v1.1 date resolver as a reference for a
later migration. Anchor records are retained, but full cross-file footnote
resolution and navigation-fragment checks are pending. Coverage is of spine
files and p elements, not a complete inventory of non-paragraph prose or
images. Work titles are TOC records, not independently verified article
boundaries. No old-ID mapping or graph re-extraction is claimed. The legacy
parser remains available with its known first-body split omission.
Event/claim modeling, historical adjudication and held-out human labels
are future stages. Never reuse old checkpoints with new IDs.
