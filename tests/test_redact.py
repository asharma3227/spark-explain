import pytest

from spark_explain.redact import Redactor, redact


@pytest.mark.parametrize(
    "text, expected, rule",
    [
        ("spark.hadoop.fs.s3a.secret.key=wJalrXUtnFEMI/K7MDENG", "spark.hadoop.fs.s3a.secret.key=<redacted>", "secret_setting"),
        ("(spark.ssl.keyPassword,hunter22)", None, None),  # tuple form has no '=', left alone
        ("--conf spark.ssl.keyPassword=hunter22 --conf x=1", "--conf spark.ssl.keyPassword=<redacted> --conf x=1", "secret_setting"),
        ("{'password': 'p@ss w0rd', 'user': 'etl'}", "{'password': <redacted>, 'user': 'etl'}", "secret_setting"),
        ('"api_key": "abc123"', '"api_key": <redacted>', "secret_setting"),
        ("fs.s3a.access.key -> AKIAIOSFODNN7EXAMPLE", "fs.s3a.access.key -> <aws-key-id>", "aws_key"),
        ("fs.s3a.access.key -> plainvalue", "fs.s3a.access.key -> <redacted>", "secret_setting"),
        ("using key AKIAIOSFODNN7EXAMPLE now", "using key <aws-key-id> now", "aws_key"),
        ("Authorization: Bearer abcdefghijklmnop.qrstu", "Authorization: Bearer <redacted>", "bearer"),
        ("jdbc:postgresql://etl:s3cret@db.internal:5432/sales", "jdbc:postgresql://<user>:<redacted>@db.internal:5432/sales", "url_credentials"),
        ("contact ankita.s+spark@example.co.uk", "contact <email>", "email"),
        ("Failed to connect to ip-10-0-1-7.ec2.internal/10.0.1.7:7337",
         "Failed to connect to <host>/<ip>:7337", None),
        ("file /home/ankita/jobs/x.py and /Users/ankita/y", "file /home/<user>/jobs/x.py and /Users/<user>/y", "home"),
        ("role arn:aws:iam::123456789012:role/etl", "role arn:aws:<service>:<region>:<account>:role/etl", "aws_account"),
        ("eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U", "<jwt>", "jwt"),
    ],
)
def test_rules(text, expected, rule):
    result = redact(text)
    assert result.text == (expected if expected is not None else text)
    if rule:
        assert result.counts[rule] >= 1


@pytest.mark.parametrize(
    "text",
    [
        "org.apache.spark.SparkException: Job aborted due to stage failure: Task 3 in stage 2.0 failed 4 times",
        "\tat org.apache.spark.sql.execution.datasources.FileFormatWriter$.write(FileFormatWriter.scala:251)",
        "Running Spark version 3.5.1 with Scala 2.12.18",
        "[UNRESOLVED_COLUMN.WITH_SUGGESTION] A column with name `amount` cannot be resolved. SQLSTATE: 42703",
        "py4j.protocol.Py4JJavaError: An error occurred while calling o85.parquet.",
        "Reference `token` is ambiguous, could be: [`a`.`token`, `b`.`token`].",
        "password authentication failed for user \"etl\"",
    ],
)
def test_errors_and_code_are_left_alone(text):
    assert redact(text).text == text


def test_private_keys_are_removed_whole():
    text = "key:\n-----BEGIN RSA PRIVATE KEY-----\nMIIEow\nabc\n-----END RSA PRIVATE KEY-----\nafter"
    assert redact(text).text == "key:\n<private-key>\nafter"


def test_extra_patterns_and_counts():
    r = Redactor([r"acme-[a-z]+-bucket"]).redact("s3a://acme-raw-bucket/x from 10.0.0.1 and 10.0.0.2")
    assert r.text == "s3a://<redacted>/x from <ip> and <ip>"
    assert r.counts == {"ipv4": 2, "custom_1": 1}
    assert r.total == 3


def test_invalid_extra_pattern_is_reported():
    with pytest.raises(ValueError, match="not a valid regex"):
        Redactor(["(unclosed"])


def test_fixture_logs_keep_their_errors(fixture_path):
    from spark_explain.analysis import analyze
    from spark_explain.ingest import parse_lines

    for name in ("executor_oom.log", "yarn_memory_kill.log", "pyspark_udf_error.log", "pyspark_unresolved_column.log"):
        with open(fixture_path(name)) as fh:
            raw = fh.read()
        before = analyze([parse_lines(name, raw.splitlines())]).root_cause
        after = analyze([parse_lines(name, redact(raw).text.splitlines())]).root_cause
        assert before.type == after.type, name
        assert before.line.number == after.line.number, name
