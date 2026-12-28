/** Examples shown in the toolkit. Each command and method is covered by sdk/tests. */

export const python = (origin: string) => [
  {
    title: "Install",
    code: `# from a clone of the repository
pip install ./sdk

# the SDK and the CLI read these
export DATASENTINEL_URL=${origin}
export DATASENTINEL_API_KEY="your key"`,
  },
  {
    title: "Gate a training run",
    code: `from datasentinel import DataSentinel

client = DataSentinel()
dataset = client.datasets.upload("train.csv", "customers")

decision = client.quality_gate(dataset.id)
print(decision.status, decision.quality_score)

if decision.status == "BLOCK":
    for finding in decision.blocking:
        print(finding.severity, finding.message)
    raise SystemExit(1)`,
  },
  {
    title: "Profile and validate",
    code: `profile = client.profile(dataset.id)
print(profile.row_count, profile.missing_fraction)
print(profile.columns["income"]["numeric"]["mean"])

report = client.validate(
    dataset_id=dataset.id,
    contract="production_contract",
)
for rule in report.failed_rules:
    print(rule["severity"], rule["actual"])`,
  },
  {
    title: "Compare versions",
    code: `versions = client.datasets.versions("customers")
newest, oldest = versions[0], versions[-1]

analysis = client.compare(
    dataset.id,
    reference_version_id=oldest.id,
    config={"drift": {"psi_significant": 0.2}},
)
print(analysis.drifted_features)
for pair in analysis.changed_relationships:
    print(pair["a"], pair["b"], pair["reference"], pair["current"])
print(client.analyses.report(analysis.id, "markdown"))`,
  },
  {
    title: "Follow a dataset over time",
    code: `history = client.datasets.history("customers", column="income")
for point in history["series"]:
    print(point["number"], point["missing_fraction"], point["median"])`,
  },
  {
    title: "Repair the data and tighten the contract",
    code: `plan = client.datasets.cleaning_plan("customers")
for step in plan.steps:
    print(step["title"], step["affected"])
open("clean.py", "w").write(plan.script)  # read it, then run it

client.contracts.add_rule("production_contract", {
    "id": "range.age", "type": "value_range",
    "column": "age", "min": 18, "max": 100,
})`,
  },
];

export const cli = (origin: string) => [
  {
    title: "Everyday commands",
    code: `export DATASENTINEL_URL=${origin}
export DATASENTINEL_API_KEY="your key"

datasentinel upload train.csv --name customers --target churned
datasentinel profile customers
datasentinel validate customers --contract production_contract
datasentinel drift customers --reference 1
datasentinel datasets`,
  },
  {
    title: "Upload, check and write a report in one step",
    code: `datasentinel gate customers \\
  --file train.csv \\
  --contract production_contract \\
  --reference 1 \\
  --report report.md \\
  --fail-on-warning`,
  },
  {
    title: "Follow a dataset and repair it",
    code: `datasentinel history customers
datasentinel history customers --column income
datasentinel clean customers --output clean.py`,
  },
  {
    title: "Keep contracts in your repository",
    code: `datasentinel contract-pull production_contract > contract.yaml
datasentinel contract-push contract.yaml --note "Raise the age limit"`,
  },
];

export const EXIT_CODES = [
  { code: 0, meaning: "Success, or nothing blocks the release" },
  { code: 1, meaning: "The gate returned BLOCK, or a critical rule failed" },
  { code: 2, meaning: "Wrong usage" },
  { code: 3, meaning: "Warnings, with --fail-on-warning" },
  { code: 4, meaning: "The server refused the request or cannot be reached" },
  { code: 5, meaning: "The analysis failed or took too long" },
];

export const workflow = `name: Dataset quality gate

on:
  pull_request:
    paths: ["data/**"]

permissions:
  contents: read

jobs:
  gate:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7

      - uses: LakshanGA-DEV/datasentiel/.github/actions/quality-gate@main
        with:
          url: \${{ secrets.DATASENTINEL_URL }}
          api-key: \${{ secrets.DATASENTINEL_API_KEY }}
          dataset: customers
          file: data/train.csv
          contract: production_contract
          reference: "1"
          fail-on-warning: "false"`;
