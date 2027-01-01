import textwrap

import pytest

from spark_explain.cli import CATALOG_ENV, main

OWN = """\
id: SPK-OUR-001
title: Our warehouse quota is used up
category: storage
match:
  text: 'Quota exceeded for warehouse'
  exception: java.io.IOException
explanation: The team's warehouse quota is used up.
fixes: [Ask the platform team for more quota., Delete old snapshots.]
example: |
  24/01/15 10:00:00 ERROR Executor: Exception in task 1.0
  java.io.IOException: Quota exceeded for warehouse acme
  	at com.acme.fs.Quota.check(Quota.java:10)
"""

WRONG = """\
id: SPK-OUR-002
title: Too broad
category: memory
match:
  message: 'heap'
explanation: Anything mentioning heap.
fixes: [a, b]
example: |
  java.lang.OutOfMemoryError: Java heap space
  	at a.B.c(B.java:1)
"""


@pytest.fixture
def own(tmp_path):
    def write(name, text):
        (tmp_path / name).write_text(textwrap.dedent(text))
        return str(tmp_path)

    return write


def test_builtin_catalog_passes(capsys):
    assert main(["catalog", "check"]) == 0
    out = capsys.readouterr().out
    assert "ok    SPK-MEM-001  Out of Java heap memory" in out
    assert out.rstrip().endswith("0 failed, 0 without an example")


def test_extra_folder_is_checked_against_everything(own, capsys):
    folder = own("our.yaml", OWN)
    own("wrong.yaml", WRONG)
    assert main(["catalog", "check", "--catalog", folder, "--extra-only"]) == 1
    out = capsys.readouterr().out
    assert "ok    SPK-OUR-001" in out
    assert "fail  SPK-OUR-002  Too broad  example is explained by SPK-MEM-001 instead" in out
    assert "SPK-MEM-001  Out" not in out  # --extra-only
    assert out.rstrip().endswith("2 entries: 1 ok, 1 failed, 0 without an example")


def test_invalid_extra_entry_is_a_one_line_error(own, capsys):
    folder = own("bad.yaml", "id: nope\n")
    assert main(["catalog", "check", "--catalog", folder]) == 1
    err = capsys.readouterr().err
    assert err.startswith("spark-explain: error: bad catalog entry: ")
    assert "missing title" in err


def test_explain_uses_extra_folders(own, tmp_path, capsys):
    folder = own("our.yaml", OWN)
    log = tmp_path / "job.log"
    log.write_text(textwrap.dedent(OWN.split("example: |\n")[1]))
    assert main(["--catalog", folder, str(log)]) == 0
    assert "KNOWN ISSUE  SPK-OUR-001" in capsys.readouterr().out


def test_catalog_folders_from_the_environment(own, tmp_path, monkeypatch, capsys):
    folder = own("our.yaml", OWN)
    monkeypatch.setenv(CATALOG_ENV, folder)
    assert main(["catalog", "check", "--extra-only"]) == 0
    assert "ok    SPK-OUR-001" in capsys.readouterr().out


def test_catalog_needs_a_command(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["catalog"])
    assert exc.value.code == 1
