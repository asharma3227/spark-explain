# Privacy

spark-explain runs locally and makes no network requests of its own. Log contents only
leave your machine if you use `--ai` or `--ai-always`, and then only to the provider you
configured.

## What is sent

Not the log. The provider gets a short excerpt (at most 150 lines and 12,000 characters):

- a few lines of context before the root cause;
- the root cause's exception block, with only the first frames under each exception;
- the line of each failure signal, such as a container kill or exit code;
- the first line of the other top findings;

plus a summary of the root cause and, if there is one, the catalog entry that matched.
File names are included without their folders.

## What is redacted

Before anything is sent, every line goes through these rules:

| Rule | Example | Becomes |
| --- | --- | --- |
| settings whose name contains password, secret, token, api key, access key, private key, credential | `spark.hadoop.fs.s3a.secret.key=abc` | `...secret.key=<redacted>` |
| credentials in URLs | `jdbc:postgresql://etl:pw@db:5432/x` | `jdbc:postgresql://<user>:<redacted>@db:5432/x` |
| AWS access key ids | `AKIA...` | `<aws-key-id>` |
| bearer and basic tokens, JWTs, private key blocks | `Bearer eyJ...` | `Bearer <redacted>` |
| email addresses | `someone@example.com` | `<email>` |
| IPv4 addresses and `ip-10-0-0-1...` host names | `10.0.1.7` | `<ip>` |
| user names in home folders | `/home/ankita/job.py` | `/home/<user>/job.py` |
| AWS account ids in ARNs | `arn:aws:iam::123456789012:role/x` | `arn:aws:<service>:<region>:<account>:role/x` |

Add your own patterns (bucket names, customer ids, internal domains) under
`redact.patterns` in the config file; each match becomes `<redacted>`.

## Check before you send

```bash
spark-explain --dry-run driver.log
```

prints the exact document the provider would receive and, on stderr, how many lines
would be sent and how many values of each kind were redacted. Nothing is sent.

Redaction is pattern based and cannot recognise every secret. If your logs can contain
sensitive data the rules do not cover, add patterns, review a dry run, and choose a
provider that runs where your data is allowed to go.
