import io

from spark_explain.analysis import analyze
from spark_explain.ingest import parse_lines, read_inputs, split_yarn_aggregated


def test_split_by_container_and_log_type(fixture_path):
    logs = read_inputs([fixture_path("yarn_aggregated.log")])
    names = [log.source.rsplit(" ", 1)[1] for log in logs]
    # the empty stdout section is dropped
    assert names == [
        "container_1705300000000_0042_01_000001/stderr",
        "container_1705300000000_0042_01_000003/stderr",
    ]
    driver, executor = logs
    assert driver.lines[0].number == 10 and driver.lines[0].text == "Preparing Local resources"
    assert not any("LogType" in line.text or "End of" in line.text for log in logs for line in log.lines)


def test_findings_point_at_the_container(fixture_path):
    result = analyze(read_inputs([fixture_path("yarn_aggregated.log")]))
    root = result.root_cause
    assert root.type == "java.lang.OutOfMemoryError"
    assert "container_1705300000000_0042_01_000003/stderr" in root.line.source
    assert root.count == 3  # executor (twice) and the driver's abort message


def test_works_on_standard_input(fixture_path):
    with open(fixture_path("yarn_aggregated.log")) as fh:
        logs = read_inputs(["-"], stdin=io.StringIO(fh.read()))
    assert logs[0].source == "<stdin> container_1705300000000_0042_01_000001/stderr"


def test_other_logs_are_left_alone():
    log = parse_lines("driver.log", ["24/01/15 10:00:00 INFO A: Container: not yarn output"])
    assert split_yarn_aggregated(log) is None


def test_cut_off_output_keeps_the_last_section():
    log = parse_lines("x.log", [
        "Container: container_1_0001_01_000002 on host_1",
        "LogType:stderr",
        "LogContents:",
        "java.lang.IllegalStateException: boom",
        "\tat a.B.c(B.java:1)",
    ])
    (part,) = split_yarn_aggregated(log)
    assert [line.number for line in part.lines] == [4, 5]


def test_older_log_contents_header():
    log = parse_lines("x.log", [
        "Container: container_1_0001_01_000002 on host_1",
        "=====",
        "LogType:stderr",
        "Log Upload Time:Mon Jan 15 10:21:33 +0000 2024",
        "LogLength:10",
        "Log Contents:",
        "hello",
        "End of LogType:stderr",
    ])
    (part,) = split_yarn_aggregated(log)
    assert [line.text for line in part.lines] == ["hello"]
