# datasentinel

Python SDK and command line for a DataSentinel server.

```bash
pip install ./sdk
export DATASENTINEL_URL=http://localhost:8000
export DATASENTINEL_API_KEY=<your key>
```

```python
from datasentinel import DataSentinel

client = DataSentinel()
dataset = client.datasets.upload("train.csv")
profile = client.profile(dataset.id)
decision = client.quality_gate(dataset.id)
print(decision.status, decision.quality_score)
```

```bash
datasentinel gate customers --file train.csv --report report.md
datasentinel history customers --column income
datasentinel clean customers --output clean.py
```

## What the client can do

| Call | Does |
|---|---|
| `client.datasets.upload(path, name)` | Store a file as a new dataset or as the next version |
| `client.profile(id)` | Statistics, placeholders and hints; waits until they are ready |
| `client.validate(dataset_id=…, contract=…)` | Check against a contract |
| `client.compare(id, reference_version_id=…)` | Drift. `changed_relationships` lists pairs of columns that no longer go together |
| `client.quality_gate(id)` | PASS, WARNING or BLOCK, with `in_plain_words` |
| `client.datasets.history(name, column=…)` | Size, quality, drift and one column over all versions |
| `client.datasets.cleaning_plan(name)` | A pandas script that repairs what the profile found |
| `client.contracts.draft(version_id, name)`, `add_rule(name, rule)` | Write contracts from code |
| `client.datasets.archive`, `restore`, `erase` | Hide, bring back, delete for good |
| `client.analyses.report(id, "markdown")` | The report as Markdown, HTML or JSON |

`datasentinel --help` lists every command and exit code.
