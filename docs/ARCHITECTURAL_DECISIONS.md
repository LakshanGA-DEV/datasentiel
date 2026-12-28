# Architectural decisions

Short records of the choices that shape the code, with what was given up.

## 1. A modular monolith

One Python code base runs as API and as worker. The analysis engine is a separate package without web or database imports.
**Why:** one deployment, one set of types, and the engine can be tested and benchmarked alone.
**Cost:** API and worker are released together.

## 2. PostgreSQL holds the job queue, Redis only rings the bell

A job is a row, written in the same transaction as its analysis. Workers claim rows with `FOR UPDATE SKIP LOCKED`. Redis carries a
wake-up signal without content.
**Why:** a job can never exist without its analysis or the other way round, and losing Redis loses nothing.
**Cost:** a worker that misses the signal finds the job on its next poll, a few seconds later.

## 3. Every analysis runs in a child process

**Why:** a crash, a memory problem or a timeout ends one job and not the worker. Cancelling is a kill.
**Cost:** roughly 0.3 s of start-up per job. A fork server keeps the libraries loaded to make this smaller.

## 4. Values are read as text first

CSV files are parsed into strings. Types are inferred over all values, and only then is a typed copy written.
**Why:** a column with 20 unreadable values out of 5,000 is still an integer column with 20 invalid values. Reading types directly would
either fail or silently turn the whole column into text.
**Cost:** ingestion does two passes.

## 5. Drift needs two things: detectable and large

A feature drifts when a hypothesis test rejects after correction for the number of features **and** an effect size passes its
threshold. See [DRIFT_DETECTION.md](DRIFT_DETECTION.md).
**Why:** with many rows every tiny change is significant, and with few rows large differences appear by chance. Either condition
alone gives false alarms. The measurements are in [BENCHMARK_RESULTS.md](BENCHMARK_RESULTS.md).
**Cost:** weak changes below the thresholds are not reported as drift.
**Changed in 1.1:** the false discovery rate went from 5% to 1%, and categories are also judged by the share of rows that moved. PSI alone overlooked
a category that took 10% of the rows from a large one, and the stricter rate keeps chance findings out in return.

## 6. Missing evidence is never a pass

A score dimension without evidence is empty and its weight is spread over the others, next to a visible coverage figure. A check that
could not run is listed as such.
**Cost:** users see "not evaluated" more often than in tools that show 100% by default.

## 7. History is enforced by the database

Triggers reject changes to completed analyses, contract versions, policy versions, audit events and the content of dataset versions.
**Why:** a report must mean the same thing next year, also when application code has a bug.
**Cost:** correcting a record means creating a new one.
**Changed in 1.1:** an owner can erase a whole dataset. The deletion has to announce itself inside its own transaction, so a bug elsewhere still cannot
delete history, and the audit log keeps the event.

## 8. An expression language of our own

Row rules such as `end_date >= start_date` are tokenised, parsed and evaluated with numpy by about 300 lines of code. Python's `eval`
is not involved, and regular expressions run on RE2, which has no exponential cases.
**Why:** contracts are user input.
**Cost:** only the documented operators and functions exist.

## 9. Statistics written out, SciPy as referee

PSI, KS, Wasserstein, chi-square and Benjamini-Hochberg are implemented from their definitions; SciPy supplies special functions. The
tests compare every one with SciPy's independent implementation and with worked examples.
**Why:** the exact p-value, the binning and the zero handling are visible and documented.
**Cost:** more code to maintain than calling SciPy.

## 10. The web server proxies the API

The browser only talks to the web server, which forwards `/api`.
**Why:** the session cookie stays first-party, no CORS, one public port.
**Cost:** uploads pass through the web server, and the API sees its address and not the visitor's
(see [DEPLOYMENT_GUIDE.md](DEPLOYMENT_GUIDE.md#client-addresses)).

## 11. Explanations are templates

Every sentence in a report is built from a computed number.
**Why:** it works offline, costs nothing, sends no data anywhere and cannot invent a cause.
**Cost:** the text is plain.

## 12. The server proposes repairs and never makes them

The repair script is text. It is written from the profile, and a person reads it and runs it on their own copy.
**Why:** what is wrong in a dataset is a decision about its meaning. A tool that changes data in silence is what this project warns about. And the server
never has to execute generated code.
**Cost:** one more step for the user: run the script and upload the result as the next version.

## 13. Placeholders are read as missing before a comparison

When 3% of a column are 99999, its mean moves by many standard deviations although nothing drifted. Certain placeholders are therefore counted as missing
in drift, completeness and drafted contracts, and shown under their own name everywhere.
**Cost:** a legitimate value that looks exactly like a filler, lies apart from all others and is rare would be read as missing. The rule is strict for this reason, and the
result always says which value was treated this way.
