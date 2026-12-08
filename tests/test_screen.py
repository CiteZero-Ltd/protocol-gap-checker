# Copyright (C) 2026 CiteZero Ltd
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The free screen of supplementary files: no model call."""

import base64
import io

from protocol_gap_checker.cli import screen_supplements
from protocol_gap_checker.ingest.screen import screen_file, screen_text
from protocol_gap_checker.web.app import make_app
from tests.test_web import Recorder, call, xml_body

METHODS = ("Supplementary Methods. Sections were fixed in 4% paraformaldehyde, blocked with 5% goat serum "
           "and incubated overnight with primary antibody against CD3 (1:200, Abcam, cat. no. ab16669). "
           "After washes, secondary antibodies were applied for 1 h.")
DATA = "Table S2. Differentially expressed genes. Gene, log2 fold change, adjusted P value. ACTB 0.1 0.9."


def test_methods_file_is_read_with_a_verbatim_example():
    s = screen_text("s1.txt", METHODS)
    assert s.verdict == "read" and s.antibody_mentions >= 2 and len(s.step_kinds) >= 3
    assert s.example and s.example in " ".join(METHODS.split())


def test_data_table_is_skipped():
    s = screen_text("s2.txt", DATA)
    assert s.verdict == "skip" and "probably not" in s.reason


def test_in_between_is_unsure():
    s = screen_text("s3.txt", "Figure S4. Western blot with antibodies from Abcam at 1:1000.")
    assert s.verdict == "unsure" and s.step_kinds == ["dilution", "supplier"]


def test_legend_without_details_is_skipped():
    s = screen_text("s5.txt", "Figure S4. Western blot of lysates; full uncropped images.")
    assert s.verdict == "skip" and "no staining details" in s.reason
    s = screen_text("s6.txt", "Figure S5. Immunofluorescence of cells incubated with drug for 24 h.")
    assert s.verdict == "skip" and "one step word" in s.reason


def test_catalogue_hash_and_abcam_codes_are_identifiers():
    assert "identifiers" in screen_text("s7.txt", "beta-tubulin antibody, Cat # 2146").step_kinds
    assert "identifiers" in screen_text("s8.txt", "gamma-H2AX antibody (ab81299)").step_kinds


def test_unreadable_type_and_empty_text_are_skipped():
    assert screen_file("t.xlsx", b"PK..").verdict == "skip"
    assert screen_file("e.txt", b"   ").verdict == "skip"


def test_cli_asks_only_about_unsure_files(tmp_path, monkeypatch):
    files = {"m.txt": METHODS, "d.txt": DATA, "u.txt": "Figure S4. Western blot with antibodies from Abcam at 1:1000."}
    paths = []
    for n, t in files.items():
        (tmp_path / n).write_text(t)
        paths.append(str(tmp_path / n))
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    asked = []
    keep, rec = screen_supplements(paths, "ask", ask=lambda q: asked.append(q) or "n", out=io.StringIO())
    assert [p.split("/")[-1] for p in keep] == ["m.txt"] and len(asked) == 1 and "u.txt" in asked[0]
    assert {r["file"]: r["decision"] for r in rec} == {"m.txt": "read", "d.txt": "skip", "u.txt": "skip"}


def test_cli_not_interactive_reads_unsure(tmp_path, monkeypatch):
    (tmp_path / "u.txt").write_text("Figure S4. Western blot with antibodies from Abcam at 1:1000.")
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    keep, rec = screen_supplements([str(tmp_path / "u.txt")], "ask", out=io.StringIO())
    assert keep and rec[0]["decision"] == "read"


def _f(name, text):
    return {"name": name, "data": base64.b64encode(text.encode()).decode()}


def test_web_screen_needs_no_key_and_makes_no_model_call():
    r = Recorder()
    app = make_app(False, r.client, r.check)
    code, _, payload = call(app, "POST", "/api/screen", {"supplements": [_f("m.txt", METHODS), _f("d.txt", DATA)]})
    import json
    out = json.loads(payload)["screens"]
    assert code == 200 and [s["verdict"] for s in out] == ["read", "skip"] and not r.keys and not r.docs


def test_web_check_keeps_the_screen_record():
    r = Recorder()
    app = make_app(True, r.client, r.check)
    screen = [{"file": "d.txt", "verdict": "skip", "decision": "skip", "reason": "probably not", "extra": "x"}]
    code, _, payload = call(app, "POST", "/api/check", xml_body(screen=screen))
    import json
    res = json.loads(payload)
    assert code == 200 and res["supplements_screen"] == [{k: v for k, v in screen[0].items() if k != "extra"}]


def _docx(paragraphs):
    import zipfile
    b = io.BytesIO()
    body = "".join(f'<w:p><w:r><w:t>{p}</w:t></w:r></w:p>' for p in paragraphs)
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/'
                   f'wordprocessingml/2006/main"><w:body>{body}</w:body></w:document>')
    return b.getvalue()


def test_word_files_are_screened_and_read():
    from protocol_gap_checker.ingest.docx import docx_text
    data = _docx(["Supplementary Methods", METHODS])
    assert "paraformaldehyde" in docx_text(data)
    assert screen_file("s.docx", data).verdict == "read"


def test_a_folder_becomes_its_files_without_hidden_ones(tmp_path):
    from protocol_gap_checker.cli import expand_supplements
    (tmp_path / "sub").mkdir()
    (tmp_path / "a.pdf").write_bytes(b"x")
    (tmp_path / "sub" / "b.txt").write_text("y")
    (tmp_path / ".DS_Store").write_bytes(b"z")
    got = [p.split("/")[-1] for p in expand_supplements([str(tmp_path)])]
    assert got == ["a.pdf", "b.txt"]
