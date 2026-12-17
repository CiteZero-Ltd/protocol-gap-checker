# G-CAP: Gap Checker for Antibody Protocols

(Repository and package: `protocol-gap-checker`; command: `gapcheck`.)

Reads the Methods text of a paper and lists, for each antibody-staining protocol, which
conditions the text states, which it does not, and which it takes from an earlier
protocol. Every item comes with the verbatim sentence it rests on.

Scope of v0.1: antibody staining only, in western blot, immunohistochemistry,
immunofluorescence, immunocytochemistry and flow cytometry.

> **Status: v0.1.0.** Accuracy was measured on 30 papers not used to develop it (see
> "Measured accuracy" below). Every result is still a "possible gap". Known limits are listed below.

## Use

```bash
pip install -e ".[pdf]"          # from a checkout; PyMuPDF instead: ".[pymupdf]"
gapcheck check article.xml       # or .pdf, or .txt
gapcheck check article.xml --supplement supplementary_methods.txt --json result.json
```

Credentials: set `ANTHROPIC_API_KEY`, or sign in once with the `ant` command-line tool
(`ant auth login`). The default model is Claude Opus 5.5 (`--model` to change). One
paper takes about two minutes; on four trial papers a check cost US$0.30-0.60.

### Local model

```bash
ollama pull qwen3:32b                       # or any model your server offers
OLLAMA_CONTEXT_LENGTH=65536 ollama serve    # the prompt plus a Methods text needs a large context
gapcheck check article.xml --local qwen3:32b
```

`--local MODEL` sends the check to a model server you run instead of Anthropic. Any
server with an OpenAI-compatible chat endpoint works: Ollama (the default address,
`http://localhost:11434/v1`), llama.cpp's `llama-server`, LM Studio or vLLM; give its
address with `--local-url` or `GAPCHECK_LOCAL_URL`, and a key, if it needs one, in
`GAPCHECK_LOCAL_KEY`. The same flags work for `gapcheck serve` and `gapcheck eval run`.

The tool refuses to give a result when the server cut the input to fit its context
window (Ollama does this silently with its small default) or stopped the reply at its
output limit. Quotes are checked word for word as with any model, so a weaker model
loses findings rather than inventing them. Results name the model as `local:<name>`;
its accuracy is measured separately from Claude's (`gapcheck eval` keeps them apart).

### Web page

```bash
gapcheck serve                   # http://localhost:8765/ on this computer only
```

The same check in a browser: choose a file (or paste the Methods), optionally add
supplementary files, and read the result with each finding's sentences; the result can
be downloaded as JSON. Run this way, a blank API key uses this computer's own sign-in.

For hosting, `gapcheck serve --public --host 0.0.0.0`, or any WSGI server:
`gunicorn 'protocol_gap_checker.web.app:create_public_app()' --timeout 300`. In public
mode every check must bring its own API key and the server's credentials are never
used. Put it behind an HTTPS proxy: the server itself speaks plain HTTP. The page loads
nothing from other sites (no fonts, scripts or analytics).

## Input

- **PMC article XML (best).** The Methods sections and antibody tables are read from the
  article's structure.
- **PDF.** Read with pdfplumber (MIT) by default, or PyMuPDF (AGPL) if installed and
  chosen. On four trial papers the PDF route kept 65-85% of the staining sentences
  intact, against the XML. PDF fonts can store symbols wrongly (µ read as m, ° lost), so
  check any value with a unit against the paper.
- **Plain text**, pasted or in a file.
- Supplementary files can be added one by one or as a whole folder (PDF, Word .docx or
  text; other types are listed as not read). If the article refers to supplementary
  material you did not supply, the result says so: steps described there will show as
  possible gaps.
- **A free screen runs first.** Each file's text is read on your machine, with no model
  call, and searched for antibody-staining words. Each file is then marked:
  - **read:** it names antibodies and at least three kinds of staining detail;
  - **skip:** no staining detail at all (antibodies named only in figure legends, say),
    or a single step word with no reagent detail (catalogue number, supplier, dilution),
    or no antibody or immunostaining word and at most one kind of detail;
  - **unsure:** anything in between. You decide (`--unsure ask|read|skip` on the
    command line; when there is no terminal to ask, unsure files are read).

  Skipped files are named in the result. `--screen off` reads every file. The screen
  saves cost; it can also skip a file that holds a step, which then shows as a possible gap.
  On 41 hand-labelled supplementary files it skipped none of the 5 relevant ones and left
  2 unsure; that set is small, so a miss rate of up to about a third is not ruled out.
- Figure legends are not read in v0.1.

## What the output means

- **Possible gap.** The checker did not find a step that the completeness rule
  (`config/rules/`) expects for this kind of protocol. It is a prompt to check, not a
  verdict. The paper may state the step somewhere the checker was not given (for
  example Supplementary Methods), or the checker may have missed it.
- The word **missing** appears only for item types whose precision and recall have been
  measured against papers checked by people, and met the bar in `config/claims.yaml`.
  The first measurements are below; no item type has yet been signed off against that bar,
  so every result is a possible gap.
- **Stated / named only / not found / not applicable**, for each step. **Inherited**
  marks a value the paper says was carried over from an earlier protocol in the same
  paper. **Inferred** marks a value the checker derived by a written rule (for example,
  heat retrieval from a stated temperature of 80 °C or above); the paper did not say it
  in those words.
- No evidence, no finding: every item quotes the sentence it rests on, and every quote
  is checked word for word against your text. A quote that is not in your text is
  dropped and listed.

The list of essential steps is an analytic choice, not a published standard. It is an
editable file, so you can see and change exactly what is being asked of a protocol.

## Known limits of v0.1.0

- **False alarms on supplier and catalogue.** When these are given only in a table or a
  supplementary file, G-CAP sometimes reports them as possible gaps (precision 0.35 for supplier
  and 0.75 for catalogue on 30 unseen papers; see "Measured accuracy" below).
- **Where it reads.** Methods sections and the supplementary files you give it (XML, PDF,
  Word, text). It does not read figure legends or Results, so an antibody named only there
  is missed. Spreadsheet supplements (`.xlsx`) are not read; tables inside PDFs are read as
  flattened text. A supplementary file that cannot be read (damaged or not what its name says) is
  skipped, and the result says so in a note; the rest of the paper is still checked.
- **Fallback model.** With the default model, a request that the model declines is re-run
  by Anthropic on its recommended fallback model (on the 30 development papers, 4 were
  answered by Claude Opus 5 instead of Opus 5.5). The result names the model that answered
  (`model.model_served`, `model.fallback_used`).
- **Cheaper models.** `--model` accepts any Claude model. On the development papers,
  Sonnet at medium effort and Haiku sometimes left long antibody tables out; use them with
  care until they are measured.
- **Local models.** Tested on 15 Dec 2026 on an Apple M1 laptop (16 GB) with `qwen3:8b` in Ollama
  (context 32k): the check completes, about 7-11 minutes a paper, and every quote it keeps is
  verified. Its accuracy is not measured, and a small model misses items that Claude finds (on one
  paper it listed one of two primary antibodies). Use the largest model your computer can run.

## Measured accuracy (v0.1.0)

Printed by the scoring script. Later hand edits (17 Dec 2026): where the records are kept; the note that antibody-detail rates
cover only the antibodies G-CAP found, with the gaps in those it missed (printed by a second script);
and the counts behind "counts only", taken from the scorer's output table.

Measured on 30 open-access papers G-CAP had never been run on or tuned against, drawn at random (seed 20261215; 12 cancer, 9 immunology, 9 neuroscience) from the pool of the CiteZero antibody reporting audit. The method was written down before any result was seen; the plan (sha256 9b88b01c28103cfa…), rulings, reference and scoring scripts are kept with CiteZero's evaluation records and are available on request.

**Reference.** The audit kit's own reading of each paper. Where G-CAP and the kit disagreed, one person ruled blind, not knowing which reading was G-CAP's (183 items: the kit was right on 139, G-CAP on 30, both acceptable on 1, neither applies on 7, unresolved 6). **Limit:** errors G-CAP and the kit share are not seen, because only disagreements were ruled, so these figures may overstate accuracy. Items the ruler could not settle are left out.

**Antibodies found.** 623 of 642 primary antibodies in the reference (0.97); 38 antibodies listed by G-CAP alone were not ruled and are not scored. The 19 antibodies G-CAP missed hold 47 missing details that it never reported (supplier 3, catalogue 11, clone 10, RRID 15, dilution 8; 7 papers). They are not in the rates below.

**"Possible gap" on antibody details, for the 623 antibodies G-CAP found** (a flag = the detail is missing from G-CAP's entry):

| Detail | Precision | Recall |
|---|---|---|
| supplier | 0.35 (n = 63; 95% CI 0.233–0.480 exact, 0.071–0.872 bootstrap) | counts only (22 of 22) |
| catalogue | 0.75 (n = 185; 95% CI 0.677–0.807 exact, 0.442–0.984 bootstrap) | 1.00 (n = 138; 95% CI 0.974–1.000 exact, 1.000–1.000 bootstrap) |
| clone | 0.97 (n = 352; 95% CI 0.948–0.986 exact, 0.934–1.000 bootstrap) | 1.00 (n = 342; 95% CI 0.989–1.000 exact, 1.000–1.000 bootstrap) |
| rrid | 0.98 (n = 571; 95% CI 0.970–0.993 exact, 0.943–1.000 bootstrap) | 1.00 (n = 562; 95% CI 0.993–1.000 exact, 1.000–1.000 bootstrap) |
| dilution | 0.98 (n = 207; 95% CI 0.945–0.992 exact, 0.928–1.000 bootstrap) | 1.00 (n = 202; 95% CI 0.982–1.000 exact, 1.000–1.000 bootstrap) |
| identified | 0.73 (n = 175; 95% CI 0.659–0.796 exact, 0.418–0.981 bootstrap) | 1.00 (n = 128; 95% CI 0.972–1.000 exact, 1.000–1.000 bootstrap) |

**"Possible gap" on protocol steps** (first protocol of each technique):

| Technique | Precision | Recall |
|---|---|---|
| FACS | counts only (12 of 13) | counts only (12 of 14) |
| IF | counts only (18 of 19) | counts only (18 of 18) |
| IHC | counts only (24 of 25) | counts only (24 of 25) |
| WB | 0.94 (n = 36; 95% CI 0.813–0.993 exact, 0.868–1.000 bootstrap) | 1.00 (n = 34; 95% CI 0.897–1.000 exact, 1.000–1.000 bootstrap) |
| all techniques | 0.95 (n = 93; 95% CI 0.879–0.982 exact, 0.905–0.982 bootstrap) | 0.97 (n = 91; 95% CI 0.907–0.993 exact, 0.909–1.000 bootstrap) |

Precision: of the possible gaps G-CAP reported, the share that were real gaps. Recall: of the real gaps, the share G-CAP reported; for antibody details, only gaps in antibodies G-CAP found. Rates with fewer than 30 cases are given as counts only. Intervals: exact (Clopper-Pearson) and bootstrap over papers (2,000 replicates, seed 20261208).

**Run.** Model claude-opus-5-5 (28 papers), claude-opus-5 (2 papers); papers that fell back to Opus 5: PMC11484855, PMC11619716. Prompt methods-extract-v2, rule completeness-2026-12-07, engine 0.1.0, tag gcap-unseen30-run-2026-12-15. Tokens over all 30 papers: input 1,030,684, output 690,114, cache write 38,084, cache read 257,067.

The wording stays "possible gap".

## Measuring accuracy

`gapcheck eval` measures the checker against papers coded by people with the study's
coding guide. `--truth` takes the CSV export of the guided coding form (one file per
coder, or a folder of them; a CSV that is not the Protocols table is skipped), or the
older coding workbook (`coding-workbook.xlsx`, one copy per coder). Workbooks need
`pip install 'protocol-gap-checker[eval]'`. The coded papers and the coding stay on
your machine; nothing from them belongs in this repository.

The form's Protocols export has one row per paper and technique, with the columns
`Paper ID`, `Coder`, `Technique`, `Sample`, `Mode` and one column per step (`Fixation`,
`Antigen retrieval`, `Permeabilisation`, `Blocking`, `Primary incubation`, `Secondary
incubation`, `Washes`, `Detection`, `Section thickness`), each coded `0`, `1`, `2`, `X`
or `NA`. Only blind coding counts: rows whose `Mode` is `verify`, and files named
`verify_*`, are left out, because verified papers start from a computer's answers.
Agreed answers for double-coded papers use the coder name `consensus`.

```
gapcheck eval run   --truth returns/ --papers PAPERS/ --out RESULTS/ [--runs 2]
gapcheck eval score --truth returns/ --results RESULTS/ --report report.md
gapcheck eval claims --report report.json --approved-by "Name One" --approved-by "Name Two"
```

- **run** reads each coded paper (`PAPERS/<PaperID>.xml`, `.nxml`, `.pdf` or `.txt`,
  plus any `<PaperID>_supp*` files) and saves one result per paper per run. It is the
  only step that calls the model: it states the number of calls and the likely cost,
  and asks before starting. `--runs 2` reads each paper twice to measure how often two
  runs agree. `RESULTS/` must be outside this repository, because results quote the
  papers.
- **score** makes no model calls. For each item type (technique × step) it counts how
  often the checker's "not stated / not specified" agrees with the coder's code 0 or 1:
  precision with its 95% interval, recall, Cohen's kappa between the checker and each
  coder, and between the two coders on double-coded papers. It also reports run-to-run
  agreement. The coding covers the first-described protocol per technique, so that is
  the protocol compared. Steps coded NA, or that the rule does not apply to the
  technique, are not scored and are listed.
- **claims** writes into `config/claims.yaml` only the item types that meet every part
  of the bar there, and only with two named people signing off. It refuses reports
  made from test data. Only after this does the output say "missing" for an item type.

## Feedback

Under the results, the web page has a feedback form:
- each finding can be marked right, wrong or not sure, with an optional comment;
- there are boxes for what the checker missed and for general comments.

**Nothing is stored or sent by the page.** "Email feedback" opens your own mail program with the message addressed to info@citezero.org. "Download" and "Copy" let you attach or paste it instead. The form shows exactly what will be sent.

**Quoted sentences are left out unless you tick the box.** Leave it off for an unpublished manuscript. Finding messages can still name antibodies or targets, so check the preview.

## Privacy: what leaves your machine

<!-- Keep this section exact. Update it in the same change as any code that sends data. -->

**Command-line tool**

- **With a hosted model (for example Anthropic's Claude):** the Methods text the tool
  extracted from your file, the list of antibody RRIDs found in it, and the tool's fixed
  instructions (`prompts/`) are sent over HTTPS to that model provider, using your own
  API key or sign-in. Nothing else is sent: not the rest of your file, not its name. How long the provider keeps it is set by
  your agreement with that provider, not by this tool.
- **With a local model (`--local`):** the same text goes to the model server at the
  address you give, and nothing goes to Anthropic. With the default address, or any
  `localhost` address, nothing leaves your machine. If the address is another computer
  (a lab GPU server, say), the tool says so before sending, and the text goes to that
  computer only.
- The tool sends no usage statistics, crash reports or telemetry to anyone.
- `gapcheck check` writes nothing to disk unless you pass `--json` or `--save-reply`.
  `gapcheck eval run` sends each coded paper exactly as above and writes its results
  to the `--out` folder you name. Your API key or sign-in is read by the provider's
  library and is never written anywhere by this tool.

**Web page**

- **Run on your own computer (`gapcheck serve`):** as for the command-line tool. Your
  file stays on your computer; the extracted Methods text, the RRID list and the fixed
  instructions go to the model provider with the key you type, or with this computer's
  sign-in if you leave the key blank. The local server answers only to `localhost` and
  refuses requests from other websites, so a page open in another tab cannot use your
  sign-in. With `gapcheck serve --local MODEL` the page asks for no key and sends to
  your model server as above, never to Anthropic (`--local` is not allowed with
  `--public`).
- **Hosted (`--public`):** the file you choose or the text you paste, and your API key,
  travel over HTTPS to the page's server. It reads the file in memory (never writing it
  to disk), sends the extracted Methods text, the RRID list and the fixed instructions to
  the model provider with your key, returns the result and drops everything. The server
  keeps no copy, has no database, sets no cookies, and its log records only the method,
  path and status of each request: never your text, file name or key.
- The result is shown in your browser and kept only there; "Download" saves it from the
  browser, not from the server.

## Licence

Copyright (C) 2026 CiteZero Ltd.

- Code: GNU Affero General Public License v3.0 or later (`LICENSE`).
- Codebook, rule and vocabulary files, prompts and data: Creative Commons Attribution
  4.0 International (`LICENSE-DATA`).

Contributions are welcome under the Developer Certificate of Origin; see
`CONTRIBUTING.md`. There is no contributor licence agreement.
