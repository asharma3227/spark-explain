import pytest

from spark_explain.excerpt import Excerpt, ExcerptLine
from spark_explain.suggest import Suggestion
from spark_explain.suggest.evidence import check_evidence

EXCERPT = Excerpt(
    [
        ExcerptLine("driver.log", 24, "Caused by: java.lang.OutOfMemoryError: Java heap space"),
        ExcerptLine("driver.log", 25, "\tat java.base/java.util.Arrays.copyOf(Arrays.java:3537)"),
        ExcerptLine("driver.log", 30, "Task 3 in stage 2.0 failed 4 times; aborting job"),
    ]
)


def suggestion(*evidence, confidence="high"):
    return Suggestion("s", "c", ("f",), confidence, tuple(evidence))


@pytest.mark.parametrize(
    "quote",
    [
        "Caused by: java.lang.OutOfMemoryError: Java heap space",
        "java.lang.OutOfMemoryError: Java heap space",  # part of a line
        "driver.log:24| Caused by: java.lang.OutOfMemoryError: Java heap space",  # with the prefix
        '"Task 3 in stage 2.0 failed 4 times"',  # quoted
        "at   java.base/java.util.Arrays.copyOf(Arrays.java:3537)",  # different spacing
        "...failed 4 times; aborting job",
    ],
)
def test_supported_quotes(quote):
    checked = check_evidence(suggestion(quote), EXCERPT)
    assert checked.supported == [quote]
    assert checked.grounded and checked.confidence == "high"


def test_quotes_not_in_the_log_are_unsupported():
    checked = check_evidence(
        suggestion("Container killed by YARN for exceeding memory limits", "OOM", "Java heap space"), EXCERPT
    )
    assert checked.unsupported == ["Container killed by YARN for exceeding memory limits", "OOM"]
    assert checked.supported == ["Java heap space"]


def test_no_supported_evidence_means_low_confidence():
    checked = check_evidence(suggestion("the cluster is haunted", confidence="high"), EXCERPT)
    assert not checked.grounded
    assert checked.confidence == "low"
    assert check_evidence(suggestion(confidence="medium"), EXCERPT).confidence == "low"
