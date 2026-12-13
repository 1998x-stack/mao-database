# HRE V2.2 chronology audit (draft)

Additive, metadata-only path. Do not overwrite the legacy chronology JSONL: its sequence IDs shift when gaps are repaired.

    python chronology_v22.py /path/to/private.epub --out /path/to/private-audit.json
    HRE_CHRONOLOGY=/path/to/private.epub python -m unittest discover -s tests -p test_chronology_v22.py -v

Private source audit: 159 spine members, 16,136 candidates versus 12,271 under the legacy HTML selection (3,865 missing in 14 split groups). 15,927 candidate dates have draft calendar bounds; 209 require review. All 123 original NCX fragments are absent; 95 unique normalized heading mappings and 28 body fallbacks are recorded without claiming original anchors were repaired. All date rows retain locator IDs, original marker and interpreted marker, and relative-date provenance. No EPUB or original prose is published. Independent lxml structural verification and local combined 27-test run passed; no independent historical gold labels. CI uses synthetic fixtures; private corpus tests skip unless supplied.

No legacy parser, graph, page or ID modified. Not yet an event extraction or historical-accuracy release. All parsed dates remain drafts and are not actor knowledge evidence.
