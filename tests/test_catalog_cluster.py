"""Cluster and runtime failures: the no-resources signal and the entries that explain them."""

import pytest

from spark_explain import signals
from spark_explain.analysis import analyze
from spark_explain.catalog import load_catalog
from spark_explain.ingest import parse_lines
from spark_explain.matcher import explain

NO_RESOURCES = (
    "24/01/15 02:00:{:02d} WARN YarnScheduler: Initial job has not accepted any resources; check your cluster UI "
    "to ensure that workers are registered and have sufficient resources"
)


@pytest.fixture(scope="module")
def catalog():
    return load_catalog()


def analyse(text):
    return analyze([parse_lines("driver.log", text.splitlines())])


def best(text, catalog):
    return explain(analyse(text), catalog)[0].best


def test_waiting_for_executors_is_a_failure_even_without_an_exception(catalog):
    result = analyse("\n".join(NO_RESOURCES.format(s) for s in (15, 30, 45, 0)))
    root = result.root_cause
    assert root.signal.kind == signals.NO_RESOURCES
    assert root.signal.count == 4
    assert root.title.startswith("The job was never given an executor")
    assert best("\n".join(NO_RESOURCES.format(s) for s in (15, 30)), catalog).entry.id == "SPK-CLU-001"


def test_heartbeat_timeout_names_the_gap_and_the_timeout(catalog):
    match = best(
        "WARN HeartbeatReceiver: Removing executor 7 with no recent heartbeats: 138219 ms exceeds timeout 120000 ms",
        catalog,
    )
    assert match.entry.id == "SPK-CLU-002"
    assert match.values == {"ms": "138219", "timeout": "120000"}


def test_a_broadcast_timeout_is_still_the_broadcast_entry(catalog):
    log = "\n".join([
        "org.apache.spark.SparkException: Could not execute broadcast in 300 secs. You can increase the timeout "
        "for broadcasts via spark.sql.broadcastTimeout or disable broadcast join by setting "
        "spark.sql.autoBroadcastJoinThreshold to -1",
        "\tat org.apache.spark.sql.execution.exchange.BroadcastExchangeExec.doExecuteBroadcast(BroadcastExchangeExec.scala:212)",
        "Caused by: java.util.concurrent.TimeoutException: Futures timed out after [300 seconds]",
        "\tat scala.concurrent.impl.Promise$DefaultPromise.ready(Promise.scala:259)",
    ])
    assert best(log, catalog).entry.id == "SPK-BRD-001"


def test_a_bare_futures_timeout_gets_the_generic_entry(catalog):
    log = "\n".join([
        "java.util.concurrent.TimeoutException: Futures timed out after [300 seconds]",
        "\tat scala.concurrent.impl.Promise$DefaultPromise.ready(Promise.scala:259)",
        "\tat org.apache.spark.sql.execution.exchange.BroadcastExchangeExec.doExecuteBroadcast(BroadcastExchangeExec.scala:136)",
    ])
    match = best(log, catalog)
    assert match.entry.id == "SPK-CLU-003"
    assert match.values["timeout"] == "300 seconds"


def test_task_not_serializable_names_the_class_and_field(catalog):
    log = "\n".join([
        "org.apache.spark.SparkException: Task not serializable",
        "\tat org.apache.spark.util.ClosureCleaner$.ensureSerializable(ClosureCleaner.scala:444)",
        "Caused by: java.io.NotSerializableException: com.acme.crm.CrmClient",
        "Serialization stack:",
        "\t- object not serializable (class: com.acme.crm.CrmClient, value: com.acme.crm.CrmClient@5b2c41f)",
        "\t- field (class: com.acme.etl.PushToCrm$$anonfun$main$1, name: client$1, type: class com.acme.crm.CrmClient)",
        "\tat org.apache.spark.serializer.SerializationDebugger$.improveException(SerializationDebugger.scala:41)",
    ])
    match = best(log, catalog)
    assert match.entry.id == "SPK-SER-002"
    assert match.values["class"] == "com.acme.crm.CrmClient"
    assert "here through the field client$1." in " ".join(match.explanation.split())


def test_stack_overflow_inside_a_py4j_error(catalog):
    log = "\n".join([
        "py4j.protocol.Py4JJavaError: An error occurred while calling o421.count.",
        ": java.lang.StackOverflowError",
        "\tat org.apache.spark.sql.catalyst.trees.TreeNode.mapChildren(TreeNode.scala:679)",
    ])
    assert best(log, catalog).entry.id == "SPK-JVM-001"
