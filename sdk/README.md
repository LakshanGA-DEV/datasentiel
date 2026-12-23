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
```

`datasentinel --help` lists every command and exit code.
