from eegqc.report import write_report


def test_report_escapes_html_in_filename(tmp_path):
    report = tmp_path / "report.html"

    write_report([{"file": "<b>bold</b>", "status": "ok"}], report)

    text = report.read_text(encoding="utf-8")
    assert "<b>bold</b>" not in text
    assert "&lt;b&gt;bold&lt;/b&gt;" in text
