# Phase 1: Evidence Engine

Depends on Foundation (PR #3). No existing parser, graph, checkpoint or
decision data is modified. Build a separate local database from a verified
Foundation input:

    python evidence.py --source .local/corpus.sqlite --output .local/evidence.sqlite
    python -m unittest discover -s tests -v

The input is opened read-only. The output must not exist. No model calls or
network access. Do not commit the output database or full-text exports.

## New tables

- temporal: one row per chronology candidate; raw marker remains in entry.
  JSON encodes days, months, symbolic periods/seasons, ranges, date lists,
  alternatives, fuzzy dates, annual markers and explicit unresolved states.
  Relative dates retain the previous entry ID and reset at source/year/volume
  boundaries. No implicit year rollover or exact-day inheritance from a range.
- link_resolution: one row per paragraph-local href. Anchors include id/name
  attributes on paragraph elements and their descendants, not just a tags.
  Ambiguous or absent targets, external links and file-only links remain
  explicitly classified. A resolved link is not necessarily a footnote.
- claim: statement and epistemic status, with separate nullable event,
  knowledge and record time fields. They are user-supplied text at this stage,
  not yet a validated chronology of what actors knew.
- claim_evidence: source paragraph ID, zero-based Unicode character start
  and exclusive end, verbatim quote, stance (supports/contradicts/context).
  Python and SQL insert trigger reject nonmatching spans; SQL update trigger
  requires explicit replacement. The check proves text correspondence, not
  logical entailment. No historical claims are generated automatically.
  Clients must enable SQLite foreign_keys; corpus rows are treated as immutable.

Example inspection:

    SELECT e.raw_date,t.kind,t.value_json
    FROM temporal t JOIN entry e ON e.id=t.entry_id
    WHERE t.kind IN ('unresolved','unresolved_relative');

## Measured results

Input hashes are those in foundation-baseline.json. See evidence-baseline.json.
16,136 temporal rows; 16,131 have a structured kind, 5 remain unresolved.
This is coverage, not human-validated accuracy. The original 14,842 exact
dates are retained; 1,289 further markers acquire non-exact semantics.
All 12,536 recorded hrefs resolve to paragraph anchors. A separate local
lxml scan of original XML matched all targets (12,531 chronology, 5 works).
Navigation and links outside paragraphs are outside this measurement.
Two complete builds produced identical SQLite hashes in the tested environment.
Seven local tests passed (four Foundation, three Evidence).

## Remaining work

Held-out human date labels, complex mixed date syntax, cross-edition mapping,
legacy ID migration, a committed independent link audit runner, full footnote
role classification and navigation validation remain pending. The claim model
does not enforce temporal leakage or prove source entailment. Historical
event extraction, claim adjudication and decision-case links are future work.
