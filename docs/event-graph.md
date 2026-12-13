# Phase 2: Temporal Event Graph

Stacked on Evidence Engine (#4). An additive local-only occurrence proposal
layer, not an adjudicated history or a complete extraction. Existing JSONL
graphs, decisions, Pages and prior importers remain unchanged.

## Build

From the repository after checking out the Phase 2 branch:

    python foundation.py --chronology /path/chronology.epub --works /path/works.epub
    python evidence.py --source .local/corpus.sqlite --output .local/evidence.sqlite
    python event_graph.py --source .local/evidence.sqlite --output .local/events.sqlite
    python -m unittest discover -s tests -v

Optional independent raw-EPUB audit (requires lxml):

    python benchmarks/verify_events.py --chronology /path/chronology.epub --db .local/events.sqlite

Optional local legacy import; add both --legacy-nodes and --legacy-edges
with paths to one matching JSONL graph pair (raw or cleaned). Original JSONL
payloads, node IDs, and duplicate edges stay in separate tables. Missing
endpoints or duplicate node IDs cause the staged build to fail; no historical
occurrence is inferred. Do not commit source archives, databases or exports.

## Contract

- event: immutable source-anchored proposal. ID is a SHA-256 of entry ID,
  paragraph ID, Unicode character interval and kind. The same pair of people
  may occur repeatedly even within one paragraph. Repeated mention of one
  real-world occurrence is not automatically deduplicated; that requires
  subsequent adjudication.
- participant: immutable mention span inside the event span, with a role.
  Pilot roles are grammatical_subject and named_counterparty, not verified
  historical roles or proof that the named person is a particular entity.
- entity / entity_alias: explicit identity IDs. Names are not unique;
  lookup returns all candidates, and even one match is not auto-confirmed.
- identity_decision: explicit candidate/confirmed/rejected judgment with
  rationale and evidence paragraph. At most one confirmed identity per mention.
  Upsert retains the current decision, not full review history. Human review
  and source support are procedural requirements, not proven by a status field.
- event_claim: link to the Evidence claim ledger; no automatic claim creation.
- event_context: the enclosing entry's temporal value is context, not a
  verified event date or actor's knowledge time.
- candidate_queue: every chronology entry, including those with zero proposals.
- legacy_node / legacy_edge: separate unchanged payloads; no conversion to
  event occurrences or stable identity mapping.

SQL insert triggers reject false or out-of-scope spans. Source corpus rows
must remain immutable; clients must enable foreign_keys. Explicit event and
participant IDs are stable for the same edition, rule and span. Output path
must not already exist; the source is read-only and output staged.

## Pilot and measured checks

The narrow explicit_surface_v1 rule matches only fixed names following
explicit Mao-subject conversation/meeting constructions. It deliberately
does not infer implicit subjects, parse quotations or assign true identities.
A match can be a retrospective mention or a reference to a different event;
all event rows are unverified proposals. No semantic precision/recall claim.

Local direct Git checkout was blocked by DNS. Five new contract tests passed;
the upstream synthetic end-to-end test was skipped locally and is included
for repository CI. Two original EPUBs were independently scanned using lxml
into a compatible minimal input database; temporal fields were stubbed as
unresolved in that smoke test, so no upstream temporal accuracy is asserted.
The real source hashes match foundation-baseline.json. 29,200 paragraphs,
16,443 entry/paragraph links, 16,136 queue entries, six conversation proposals
and twelve mention records. All raw candidate locators and proposal/role spans
matched an independent literal-string scan. Repeat builds of that smoke input
were byte-identical. See event-baseline.json for counts. The audit runner uses
the database's entry/paragraph membership; it checks raw locators and literal
matches, not independent semantic or entry-membership correctness.

Full repository CI, real upstream end-to-end rebuild, full legacy graph
migration, human-labeled gold set, identity review history, claim entailment,
multi-source occurrence reconciliation and information-boundary validation
remain separate gates. No model calls or corpus uploads.
