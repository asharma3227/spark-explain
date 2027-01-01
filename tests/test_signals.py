import pytest

from spark_explain import signals
from spark_explain.ingest import parse_lines


def find(*raw):
    return signals.find(parse_lines("t.log", list(raw)).lines)


def test_yarn_memory_kill_with_sizes():
    (kill,) = [s for s in find(
        "24/01/15 10:21:33 ERROR YarnScheduler: Lost executor 7 on ip-10-0-1-5.ec2.internal: Container killed by "
        "YARN for exceeding physical memory limits. 12.1 GB of 12 GB physical memory used. Consider boosting "
        "spark.executor.memoryOverhead."
    ) if s.kind == signals.CONTAINER_KILLED]
    assert kill.details == {"used": "12.1 GB", "limit": "12 GB", "memory": "physical"}
    assert kill.summary == "Container killed for exceeding its physical memory limit: 12.1 GB of 12 GB used"
    assert kill.line.level == "ERROR"


def test_older_yarn_wording_and_node_manager_form():
    (old,) = find("Container killed by YARN for exceeding memory limits. 5.5 GB of 5.5 GB physical memory used.")
    assert old.details["used"] == "5.5 GB"
    (nm,) = [s for s in find(
        "Container [pid=4242,containerID=container_1700000000000_0042_01_000003] is running 1.2GB beyond the "
        "'PHYSICAL' memory limit. Current usage: 5.2 GB of 4 GB physical memory used; 7.1 GB of 8.4 GB virtual "
        "memory used. Killing container."
    ) if s.kind == signals.CONTAINER_KILLED]
    assert nm.details == {"memory": "PHYSICAL", "used": "5.2 GB", "limit": "4 GB"}
    assert "physical memory limit" in nm.summary


def test_executor_lost_failure():
    (lost,) = find(
        "ExecutorLostFailure (executor 7 exited caused by one of the running tasks) Reason: Container from a bad "
        "node: container_1700000000000_0042_01_000008 on host: ip-10-0-1-5. Exit status: 137."
    )[:1]
    assert lost.kind == signals.EXECUTOR_LOST
    assert lost.details["executor"] == "7"
    assert lost.details["reason"].startswith("Container from a bad node")


@pytest.mark.parametrize(
    "text, code",
    [
        ("Container exited with a non-zero exit code 137", "137"),
        ("Exit status: 143. Diagnostics: Container killed on request. Exit code is 143", "143"),
        ("The executor with id 3 exited with exit code 137(SIGKILL, possible container OOM).", "137"),
        ("Final app status: FAILED, exitCode: 13", "13"),
        ("Container released on a *lost* node. Exit status: -100", "-100"),
    ],
)
def test_exit_codes(text, code):
    codes = [s.details["code"] for s in find(text) if s.kind == signals.EXIT_CODE]
    assert codes == [code]


def test_exit_code_zero_is_not_a_failure():
    assert find("Container exited with exit code 0") == []


def test_known_exit_codes_are_explained():
    (sig,) = find("Container exited with a non-zero exit code 137")
    assert sig.summary.startswith("Exit code 137: the container was killed with SIGKILL")
    (other,) = find("exit code 7")
    assert other.summary == "Exit code 7"


def test_heartbeat_and_stage_failures():
    found = find(
        "WARN HeartbeatReceiver: Removing executor 2 with no recent heartbeats: 125000 ms exceeds timeout 120000 ms",
        "ERROR TaskSchedulerImpl: Lost executor 2 on 10.0.0.4: Executor heartbeat timed out after 125000 ms",
        "org.apache.spark.SparkException: Job aborted due to stage failure: Task 5 in stage 3.0 failed 4 times, "
        "most recent failure: Lost task 5.3 in stage 3.0 (TID 88) (10.0.0.4 executor 2): ExecutorLostFailure "
        "(executor 2 exited unrelated to the running tasks) Reason: Executor heartbeat timed out after 125000 ms",
    )
    kinds = {s.kind: s for s in found}
    assert kinds[signals.HEARTBEAT_TIMEOUT].summary == "Executor heartbeat timed out after 125 s"
    assert kinds[signals.HEARTBEAT_TIMEOUT].count == 3
    assert kinds[signals.STAGE_FAILURE].summary == "Task 5 in stage 3.0 failed 4 times"
    assert kinds[signals.EXECUTOR_LOST].details["executor"] == "2"


def test_fetch_failure_stage_abort():
    (sig,) = [s for s in find(
        "Job aborted due to stage failure: ResultStage 3 (save at Job.scala:41) has failed the maximum allowable "
        "number of times: 4. Most recent failure reason: org.apache.spark.shuffle.FetchFailedException: x"
    ) if s.kind == signals.STAGE_FAILURE]
    assert sig.summary == "ResultStage 3 failed 4 times"


def test_repeats_are_counted_once():
    line = "Container killed by YARN for exceeding physical memory limits. 12.1 GB of 12 GB physical memory used."
    (sig,) = find(line, "INFO something else", line.replace("12.1", "12.3"))
    assert sig.count == 2
    assert sig.line.number == 1
