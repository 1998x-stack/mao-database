# Changelog

## v1.1.0 — Data quality fixes

- Preserve day lists, month lists, fuzzy dates, cross-year ranges and calendar validity.
- Resolve relative dates without inheriting unsupported precision; order same-year volume segments.
- Keep paragraph markup until the text cleaner can inspect footnote anchors.
- Reject malformed, truncated and structurally invalid LLM output; retry bounded failures.
- Do not checkpoint failed extractions; continue processing other entries and exit nonzero if failures remain.
- Add offline date and extraction regression tests.

### Migration and limitations

Existing graph files and historical checkpoint files are intentionally unchanged.
Reparse the original licensed EPUB and regenerate the graph in a separate output
location (or back up and move the existing graph/checkpoint first). Previous
checkpoints cannot distinguish historical silent failures, and changes in source
ordering may alter generated IDs. Do not resume an old checkpoint against a
newly parsed dataset. The complete EPUB and chronology JSONL are not in this
repository; full-data and live model evaluation require local access.
Event-level occurrence preservation and provenance redesign are deferred to v1.2.
