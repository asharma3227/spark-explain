import html
import json
import re

from spark_explain.cli import main

HOSTILE = """\
24/01/15 10:00:00 ERROR Executor: Exception in task 0.0 in stage 1.0 (TID 1)
java.lang.IllegalStateException: bad value <script>alert("x")</script> & "quotes" 'too'
\tat com.acme.Job.run(Job.java:10)
"""


def html_of(args, capsys):
    code = main([*args, "--format", "html"])
    return code, capsys.readouterr().out


def test_single_report_page(fixture_path, capsys):
    code, page = html_of([fixture_path("executor_oom.log")], capsys)
    assert code == 0
    assert page.startswith("<!doctype html>")
    assert "<title>spark-explain: Out of Java heap memory</title>" in page
    assert "SPK-MEM-001 \u00b7 Out of Java heap memory" in page
    assert '<span class="chip good"><i aria-hidden="true">\u2713</i>Explained</span>' in page
    assert "<h3>What to try</h3>" in page and "<ol>" in page


def test_log_text_is_escaped(tmp_path, capsys):
    log = tmp_path / "bad.log"
    log.write_text(HOSTILE)
    code, page = html_of([str(log)], capsys)
    assert code == 0
    assert "<script>alert" not in page
    assert html.escape('<script>alert("x")</script>', quote=True) in page
    code, page = html_of(["--each", str(log)], capsys)
    assert "<script>alert" not in page
    # the tooltip data is HTML-escaped JSON that decodes back to the log names
    logs = re.search(r'data-logs="([^"]*)"', page).group(1)
    assert json.loads(html.unescape(logs)) == [str(log)]


def test_pages_are_self_contained(fixture_path, capsys):
    for args in ([fixture_path("executor_oom.log")], ["--each", fixture_path("yarn_aggregated.log")]):
        _, page = html_of(args, capsys)
        assert not re.search(r"<(?:link|img|iframe)\b|<script\s+src=|@import|url\(", page)
        assert "prefers-color-scheme:dark" in page


def test_dashboard(fixture_path, tmp_path, capsys):
    out = tmp_path / "dash.html"
    code = main(["--each", "--format", "html", "-o", str(out), fixture_path("yarn_aggregated.log"),
                 fixture_path("clean_run.log"), fixture_path("unknown_failure.log")])
    assert code == 0
    assert f"wrote {out}" in capsys.readouterr().err
    page = out.read_text()
    tiles = re.findall(r'<div class="label">([^<]+)</div><div class="value">(\d+)</div>', page)
    results = dict(tiles)
    assert int(results["Logs"]) >= 3 and int(results["With a failure"]) >= 2
    assert page.count('class="track"') == len(re.findall(r'<div class="name"', page)) >= 2
    assert 'aria-label="SPK-MEM-001 Out of Java heap memory:' in page
    assert "<b>unknown</b> org.apache.iceberg.exceptions.CommitFailedException" in page
    assert '<span class="chip neutral"><i aria-hidden="true">\u2013</i>No failure found</span>' in page
    assert '<span class="chip warning"><i aria-hidden="true">!</i>Not in the catalog</span>' in page


def test_no_failure_page(fixture_path, capsys):
    code, page = html_of([fixture_path("clean_run.log")], capsys)
    assert code == 2
    assert "<title>spark-explain: no failure found</title>" in page
    code, page = html_of(["--each", fixture_path("clean_run.log")], capsys)
    assert code == 2 and 'class="track"' not in page and "<script>" not in page


def test_output_option_for_every_format(fixture_path, tmp_path, capsys):
    for fmt in ("text", "json", "markdown", "html"):
        out = tmp_path / f"report.{fmt}"
        assert main(["--format", fmt, "-o", str(out), fixture_path("executor_oom.log")]) == 0
        assert out.read_text().strip()
    assert capsys.readouterr().out == ""
    assert main(["-o", str(tmp_path / "missing" / "r.txt"), fixture_path("executor_oom.log")]) == 1
    assert "cannot write" in capsys.readouterr().err
