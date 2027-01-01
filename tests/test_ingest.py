import gzip
import io

import pytest

from spark_explain.ingest import Line, clean_line, parse_lines, read_inputs


@pytest.mark.parametrize(
    "raw, text, level",
    [
        # Spark's default log4j layout
        ("24/01/15 10:21:33 ERROR Executor: Exception in task 0.0 in stage 1.0 (TID 1)",
         "Exception in task 0.0 in stage 1.0 (TID 1)", "ERROR"),
        ("24/01/15 10:21:33 WARN TaskSetManager: Lost task 3.0 in stage 2.0 (TID 7)",
         "Lost task 3.0 in stage 2.0 (TID 7)", "WARN"),
        # ISO timestamps with a logger
        ("2024-01-15 10:21:33,123 ERROR Executor: boom", "boom", "ERROR"),
        ("2024-01-15T10:21:33.123Z INFO SparkContext: Running Spark version 3.5.1",
         "Running Spark version 3.5.1", "INFO"),
        # EMR / Hadoop layout: thread, logger and source location
        ("2024-01-15 10:21:33,123 ERROR [Executor task launch worker for task 1.0] executor.Executor "
         "(Logging.scala:logError(98)) - Exception in task 1.0",
         "Exception in task 1.0", "ERROR"),
        # log4j2 with a thread after the level and " - " separator
        ("2024-01-15 10:21:33.123+0000 WARN [main] org.apache.spark.SparkConf - ignoring x",
         "ignoring x", "WARN"),
        ("2024-01-15 10:21:33 WARNING Utils: careful", "careful", "WARN"),
    ],
)
def test_prefixes_are_removed(raw, text, level):
    assert clean_line(raw) == (text, level)


def test_exception_right_after_level_is_not_taken_for_a_logger():
    text, level = clean_line("2024-01-15 10:21:33 ERROR java.io.IOException: No space left on device")
    assert text == "java.io.IOException: No space left on device"
    assert level == "ERROR"


def test_lines_without_a_prefix_keep_their_indentation():
    assert clean_line("\tat org.apache.spark.rdd.RDD.iterator(RDD.scala:329)\n") == (
        "\tat org.apache.spark.rdd.RDD.iterator(RDD.scala:329)",
        None,
    )
    assert clean_line('  File "/app/job.py", line 12, in <module>') == (
        '  File "/app/job.py", line 12, in <module>',
        None,
    )


def test_colour_codes_and_carriage_returns_are_removed():
    raw = "\x1b[31m24/01/15 10:21:33 ERROR Executor: \x1b[1mboom\x1b[0m\r\n"
    assert clean_line(raw) == ("boom", "ERROR")


def test_line_numbers_are_kept():
    log = parse_lines("driver.log", ["first\n", "24/01/15 10:00:00 INFO A: second\n", "third"])
    assert [(line.number, line.text) for line in log.lines] == [(1, "first"), (2, "second"), (3, "third")]
    assert log.lines[1] == Line("driver.log", 2, "second", "INFO")
    assert log.lines[1].where == "driver.log:2"


def test_reads_plain_and_gzip_files(tmp_path):
    plain = tmp_path / "driver.log"
    plain.write_text("one\ntwo\n", encoding="utf-8")
    packed = tmp_path / "executor.log.gz"
    with gzip.open(packed, "wt", encoding="utf-8") as fh:
        fh.write("alpha\nbeta\n")

    logs = read_inputs([str(plain), str(packed)])

    assert [log.source for log in logs] == [str(plain), str(packed)]
    assert [line.text for line in logs[1].lines] == ["alpha", "beta"]


def test_gzip_is_detected_by_content_not_name(tmp_path):
    rotated = tmp_path / "stderr.1"
    rotated.write_bytes(gzip.compress(b"inside\n"))
    assert [line.text for line in read_inputs([str(rotated)])[0].lines] == ["inside"]


def test_folders_are_read_recursively_in_order_skipping_hidden_and_binary(tmp_path):
    (tmp_path / "b").mkdir()
    (tmp_path / "b" / "stderr").write_text("executor\n")
    (tmp_path / "a.log").write_text("driver\n")
    (tmp_path / ".hidden.log").write_text("skip me\n")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "config").write_text("skip me too\n")
    (tmp_path / "core.bin").write_bytes(b"\x00\x01\x02")

    logs = read_inputs([str(tmp_path)])

    assert [log.source for log in logs] == [str(tmp_path / "a.log"), str(tmp_path / "b" / "stderr")]


def test_reads_standard_input():
    logs = read_inputs(["-"], stdin=io.StringIO("24/01/15 10:00:00 ERROR Executor: boom\n"))
    assert logs[0].source == "<stdin>"
    assert logs[0].lines[0].text == "boom"


def test_invalid_utf8_does_not_stop_the_read(tmp_path):
    path = tmp_path / "latin1.log"
    path.write_bytes("caf\xe9 failed\n".encode("latin-1"))
    assert read_inputs([str(path)])[0].lines[0].text == "caf\ufffd failed"
