# Suggestions for unknown failures

The catalog explains failures people have already seen. For everything else,
`spark-explain --ai` can ask a *provider* for a suggestion. spark-explain does not
include or require any particular model or service: the provider is a command you
choose, or a plugin you install.

```bash
spark-explain --ai driver.log          # only when no catalog entry matches
spark-explain --ai-always driver.log   # ask even when one does
spark-explain --dry-run driver.log     # print what would be sent, send nothing
```

The answer appears in the report under **AI SUGGESTION**, labelled as not coming from
the catalog. It always shows the provider's confidence and the evidence it quoted; quotes
that are not in the log are listed separately, and if none of its evidence is in the log
the confidence is shown as `low` with a warning.

## Configuring the command provider

Create `~/.config/spark-explain/config.yaml` (or point `SPARK_EXPLAIN_CONFIG` at a file):

```yaml
suggest:
  provider: command
  command: [python3, /opt/tools/prompt_cli.py, --, my-model-cli, --json]
  timeout: 120            # seconds
redact:
  patterns:               # extra regexes to hide, on top of the built-in rules
    - 'acme-[a-z0-9-]+'   # bucket names
    - 'customer_\d+'
```

`SPARK_EXPLAIN_SUGGEST_COMMAND="my-suggester --json"` overrides `suggest.command`, which
is handy in CI.

### The contract

The command receives one JSON document on standard input:

| Field | Content |
| --- | --- |
| `instructions` | What to do and how to answer. |
| `answer_schema` | The JSON schema of the answer (below). |
| `root_cause` | `kind`, `type`, `title`, `error_class`, `sqlstate`, `chain`, `count` of the root cause. |
| `known_issue` | The matching catalog entry's id, title and fixes, or `null`. |
| `excerpt` | The redacted excerpt, one `file:line| text` per line, gaps marked `...`. |
| `previous_answer_error` | Present only on a retry: why the previous answer was rejected. |

It must print one JSON object on standard output:

```json
{
  "summary": "One sentence: what failed and why.",
  "cause": "The likely root cause, for a data engineer.",
  "fixes": ["Most likely fix first", "..."],
  "confidence": "low | medium | high",
  "evidence": ["a line copied exactly from the excerpt"]
}
```

A code fence or a line of text around the JSON is tolerated. An invalid answer is sent
back once with the reason; a second invalid answer, a non-zero exit or a timeout is
reported on stderr and the rest of the report is printed as usual.

[`examples/providers/prompt_cli.py`](../examples/providers/prompt_cli.py) adapts any
command that reads a prompt on standard input and prints text, which covers most local
model runners and chat command-line tools.

## Plugin providers

A Python package can provide a provider through the `spark_explain.providers` entry
point group:

```toml
[project.entry-points."spark_explain.providers"]
our-llm-gateway = "our_pkg.spark:make_provider"
```

`make_provider(options)` receives `suggest.options` from the config file and returns an
object with a `name` attribute and a `suggest(request)` method that returns a
`spark_explain.suggest.Suggestion` (use `parse_answer` to build one from a dict) or
raises `spark_explain.suggest.ProviderError`. Select it with `suggest.provider:
our-llm-gateway`.
