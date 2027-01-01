# spark-explain

Explain why a Spark or PySpark job failed. Point it at the job's log and it finds the
root cause among thousands of stack-trace lines, says what it means, and suggests fixes.

Work in progress: the first release is being built.

```bash
pip install -e .
spark-explain driver.log
```

Licensed under the MIT License.
