# methods-extract-v1 and v2: what changed from the frozen prompt v15, and why

Licence: CC BY 4.0. v15 (2026-09-22) built one research-corpus record per manuscript and
was frozen for the 1,200-paper audit. This tool reads one user's Methods text and reports
on it, so it needs a smaller prompt. The aim is to keep every rule that decides what a
step *means*, so this tool's readings stay comparable with the audit and the benchmark,
and to drop what only served the corpus.

## Kept (these decide what a step means)

| Rule | v15 source |
|---|---|
| Transcriber, never fill in from what is usual; "standard protocol" and "as previously described" state nothing | Non-negotiable rule 1 |
| Absence recorded for every step, never omitted | Rule 2, SCHEMA rule 1 |
| Verbatim source sentence for every value, no paraphrase or stitching | Rule 3, rule 6 of "six rules" |
| No dilution conversion | Rule 5 |
| Do not infer the technique | Rule 6 |
| Main text wins over supplement, conflict noted | Rule 7 |
| IF versus ICC by the paper's own word | Six rules, 1 |
| Post-primary wash first when several | Six rules, 2 |
| One-or-the-other antibody is two rows | Six rules, 3 |
| HRP with no substrate: detection value null, never inferred ECL | Six rules, 4 |
| protocol_citation kinds, including supplied_here | Six rules, 5; v9 |
| Peroxidase quench is not blocking; antifade is not a quench; melanin bleaching is not a peroxidase quench | v9, v15 change 6 |
| On ice is not 4 °C | v15 change 5 |
| Stated alternatives kept as alternatives | v15 change 13 |
| Lists for fixation, permeabilization and incubations | v13, v14 |
| washes.stage | v14 |
| Variants hold only differing steps; inherits_base means only "the paper says so" | v5, v11, v12 |
| A panel split under identical conditions is one protocol; analysis plus sorting is one protocol | v15 change 8; facs_purpose rule |
| outsourced with kinds, including vendor_kit and clinical_routine | v5, v6, v15 change 4 |
| withheld | v9 |
| prep_type vocabulary incl. tissue_section_unspecified, tissue_microarray, archival_clinical, whole_blood; may be sourced from anywhere in the Methods with a judgement note | v4, v10, v15 change 3; v6 |
| Panel with reagent_class, incl. tracer and dna_dye | v13, v15 change 2 |
| role incl. blocking; secondary with no identifier recordable; target_not_stated | v9, v15 change 1 |
| conjugate and conjugate_type (incl. oligo) | v11, v13 |
| provenance; vendor for commercial suppliers only | v7 |
| app not inferred; app_assignment not_stated | v9 |
| Flow cytometry has no detection step | v15 change 7 |
| table_row as evidence for table rows, never with source_sentence | SCHEMA 2026-09-18 |
| detection tokens incl. near_infrared and proprietary | v8, v9 |
| Controlled vocabularies for every token field | Controlled vocabulary |
| The three conditional steps | v9 |

## Dropped (they serve the corpus, not one user's check)

| Dropped | Why |
|---|---|
| ids (DOI, PMID, journal, year, title, MeSH, domain, arm), lab identity, source hashes | Corpus bookkeeping. The tool knows nothing about the paper beyond the text it is given, and should not. |
| Inclusion rule and `uses_antibody: no` records | A sampling-frame rule. Here: no staining means an empty result and a note. |
| materials: cell lines, animals, replicates (MDAR items) | A separate axis, not part of the completeness rule. Possible later tool. protocol_citation is kept because it explains a gap. |
| titrations[] | Corpus value (negative data); not used by the gap check. |
| companion_stains[] | Recorded and counted for nothing in v15. |
| enrichment, stimulation, cytometry, facs_purpose | Recorded, not scored, in v15. Not used by the rule. |
| antibodies[].validation | A third reporting axis, not part of completeness. Later tool. |
| same_reagent_as | Cross-row joins for corpus de-duplication. |
| The changelog, and every reference to ingest.py, regex_ids.py, normalize.py and the corpus scripts | Not part of this tool. Their checks are done by this tool's own code (below). |
| "Supplements are fetched before reading; stop and ask if missing" | The user supplies what they have. Missing supplements are noted, not chased. |

## Changed

| Change | Why |
|---|---|
| Each step is `{"stated": bool, "entries": [...]}` instead of an object or a list | One shape for every step lets the response be held to a strict JSON schema, so the reply cannot drift. A single entry is the old object; several are the old list. Absence is still explicit (`stated: false`). |
| Every field is always present; a value the text does not give is `""`, numbers are written as text | The API's strict-schema mode allows at most 16 nullable and 24 optional fields; this reply has hundreds. With every field required the reply's shape is guaranteed. The program turns `""` back into "not given". Absence of a step is still always explicit (`stated: false`). |
| New `anchor_sentence` per technique | The decided evidence rule: a finding about an absent step quotes the sentence that establishes the protocol. v15 had no field for it. |
| New `as_above` and `as_above_source_sentence` on an entry | The coding guide counts "washed as above" as described, and the spec requires such values to be marked inherited. v15 handled inheritance only between variants of one technique. |
| New `stated_not_done` on an entry | The coding guide's code X ("no blocking step was used"). v15 expressed it as a `none` token in some fields only. |
| Flow staining-buffer protein counts as blocking (agent, no time) | Coding guide 5.4. Aligns the reader with the human coding the accuracy is measured against. |
| A dilution alone does not describe a primary incubation | Coding guide 5.3. Implied in v15, now explicit because the rule depends on it. |
| RRIDs: chosen only from a list the program gives (`<rrids_found>`), found by regex | Same principle as v15 ("scan only"); here the scan is this tool's own, and the program re-checks every RRID against the text. |
| Catalogue numbers: copied exactly; the program checks each one occurs verbatim | Same as v15's verify_against_source, done by this tool's code. |
| Vocabulary: the model gives a token from the closed list plus `raw` | v15's "omit the key vs write null" rule existed because of ingest.py's back-filling, which this tool does not have. A deterministic raw-to-token mapper is planned and will be able to override the model's token; until then the token is the model's, and raw is always kept. |
| Numeric fields filled by the model, and must be readable in `raw` | v15 let ingest.py parse raw. Here the program checks each number against raw and drops one it cannot find there. |
| `retrieval.method`: write `hier` only when the text says so | Same as v15; the program marks heat retrieval inferred from ≥ 80 °C separately, as ingest.py did. |
| `notes` replaces `extraction.gaps` | Same prefixes ([NOTE], [JUDGEMENT], [VOCAB]); no corpus gap file. |
| Input is one Methods text, optionally with supplements; legends are not included (v3: legend sentences are read for antibodies only) | The user's text, not a fetched manuscript. v15 allowed a legend to supply conditions once the Methods establish the technique; v0.1 does not read legends. |

## Not yet decided

- Whether to keep `species` and `tissue` in the sample block. They feed the
  information-only conditional steps (peroxidase-rich tissue), nothing else.
- Whether the deterministic raw-to-token mapper should override or only flag
  disagreements with the model's token.

## methods-extract-v2 (2026-12-07): changes from v1

Each change brings the checker into line with a rule of the paper, found by the rule
alignment of 2026-12-07 (03_gap_checker/alignment). One dated commit each.

| Change | Source |
|---|---|
| New `as_above_app` on an entry: the technique of the protocol the earlier sentence describes. "As above" is credited only when it is this protocol's technique; otherwise the entry counts as nothing | A-0107 item 1: credited "of the same method in that paper" |
| Ruling 38's definition of an antibody, with its two lists, added to the Antibodies section; each excluded reagent is given a class from the existing list | A-0092 item 1 (ruling 38); kit normalize.py `antibodies_only` counts only `antibody` rows |
| `dilution` is `raw` only, copied exactly; the program parses it with the audit kit's own code, and a primary whose amount is not in one of the ten accepted forms gets a finding | A-0105 item 5 ("counted"); kit normalize.py `to_dilution`, `dilution_for_app`, `dilution_for_target`, `dilution_specified` |
| New `stain_buffer` per application. Protein in the staining buffer is no longer recorded as blocking (v1's row "Flow staining-buffer protein counts as blocking" is withdrawn); the program counts a stated stain buffer as blocking described (named only, never specified) when no blocking step is stated | Ruling 26 (RUN_RULINGS, A-0061 item 6) defines the field; Rami's ruling D5 (2026-09-22) in kit normalize.py `derive_coverage` |

## methods-extract-v3 (2026-12-08): changes from v2

Found after the blind-30 score was seen (03_gap_checker/IMPROVEMENT_PLAN_2026-12-08.md); to be
measured on papers that score has not seen.

| Change | Source |
|---|---|
| A PMC XML's figure-legend sentences that name an antibody or a staining readout are sent in a `## Figure legends` block (about 9% more article text on the blind 30) | 9 of the 16 antibodies the checker missed on the blind 30 appear only in legends, Results or the abstract; the human coder read the whole paper |
| A legend supplies antibodies only. The program discards any anchor, step value or other condition quoted from a legend (`legend_supplies_antibodies_only`) | Narrower than v15, which let a legend supply conditions once the Methods establish the technique |
