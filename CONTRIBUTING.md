# Contributing

Thank you for considering a contribution. Please read this whole file first.

## Licences

- Code (everything outside `config/`, `prompts/` and `data/`) is licensed under the
  GNU Affero General Public License, version 3 or (at your option) any later version.
  See `LICENSE`.
- The codebook, the rule and vocabulary files in `config/`, the prompts in `prompts/`
  and any data in `data/` are licensed under Creative Commons Attribution 4.0
  International. See `LICENSE-DATA`.

By contributing you agree that your contribution is licensed under the licence that
covers the files you change. There is no contributor licence agreement: you keep the
copyright in your contribution.

## Developer Certificate of Origin (required)

Every commit must be signed off. A sign-off is one line at the end of the commit
message, using your real name and an email address you can be reached at:

    Signed-off-by: Jane Researcher <jane@example.org>

`git commit -s` adds it for you. By signing off you certify the Developer Certificate
of Origin 1.1, reproduced in full in `DCO`. In short: you wrote the contribution or
otherwise have the right to submit it under this project's licences, and you
understand that the contribution and your sign-off are public and kept permanently.

An automated check refuses any pull request containing a commit without a sign-off
that matches the commit's author. If you forgot, `git commit --amend -s` (one commit)
or `git rebase --signoff main` (several) fixes it.

## Rules every change must keep

These come from the project specification and are not open to change in a pull
request:

1. Every finding shows its verbatim source sentence. No evidence, no finding.
2. Anything the text does not state is marked missing or inferred, never filled in.
   Anything taken from an earlier protocol in the same paper is marked inherited.
3. Output says "possible gap" for every item type whose precision and recall have not
   been measured against human-checked papers (`config/claims.yaml`). Only the
   evaluation harness changes that file.
4. Nothing is stored by default, and nothing leaves the user's machine except what the
   README's privacy section lists.
5. No paper full text, and no data from the research corpus, enters this repository.
   Test fixtures are written from scratch.

## Practical

- Python 3.11 or later. `pip install -e ".[dev]"`, then `pytest`.
- Tests must pass without a network connection or an API key.
- Changing `config/rules/` changes what the tool reports. Say why in the pull request,
  and give the rule file a new `rule_id` rather than silently changing an old one.
