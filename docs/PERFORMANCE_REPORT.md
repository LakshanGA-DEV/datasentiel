# Performance report

<!-- Written by `python -m benchmarks.report`. Do not edit by hand. -->

Measured with `python -m benchmarks.performance` on a small two-core cloud machine. Each run is a fresh process, repeated
3 times. Every row counts in the profile, the contract, drift per column and anomalies. Relations between columns
use at most 50,000 rows and the check for label leakage 20,000, evenly spaced over the file.

## Analysis engine

A full analysis reads the CSV file, profiles it, checks a contract, compares it with a reference of the same size,
looks for anomalies and decides. 13 columns.

| Size | Rows | File | Time (median) | Range, s | Rows per second | Peak memory |
| :-- | --: | --: | --: | --: | --: | --: |
| small | 10,000 | 0.7 MB | 0.81 s | 0.74–0.87 | 12,357 | 292 MB |
| – | 50,000 | 3.5 MB | 2.25 s | 2.08–2.50 | 22,228 | 364 MB |
| medium | 200,000 | 14.1 MB | 6.88 s | 6.63–6.96 | 29,069 | 442 MB |
| – | 600,000 | 42.4 MB | 20.14 s | 19.66–21.21 | 29,788 | 578 MB |
| large | 2,000,000 | 142.6 MB | 68.06 s | 65.89–69.62 | 29,385 | 1,152 MB |

Peak memory is that of the whole process. Python with its libraries takes 203 MB before any data is loaded.

![Time per stage and peak memory by number of rows](images/benchmarks/scaling.svg)

Seconds per stage, median:

| Rows | Ingestion | Profile | Contract | Drift | Anomalies | Gate |
| :-- | --: | --: | --: | --: | --: | --: |
| 10,000 | 0.080 | 0.273 | 0.013 | 0.144 | 0.295 | 0.001 |
| 50,000 | 0.308 | 0.614 | 0.043 | 0.385 | 0.886 | 0.001 |
| 200,000 | 1.406 | 1.484 | 0.151 | 1.176 | 2.578 | 0.002 |
| 600,000 | 4.098 | 4.212 | 0.470 | 3.589 | 7.559 | 0.001 |
| 2,000,000 | 12.691 | 12.766 | 1.678 | 13.896 | 26.275 | 0.002 |

### Scaling

The exponent of time against rows, fitted from 50,000 rows upwards. 1.0 means twice the rows take twice the time.

| Stage | Exponent |
| :-- | --: |
| Ingestion | 1.01 |
| Profile | 0.83 |
| Contract | 0.99 |
| Drift | 0.97 |
| Anomalies | 0.92 |

Columns are read one at a time, so memory grows with the rows of the widest stage and much less with the number of columns:

| Columns (100,000 rows) | Time (median) | Peak memory |
| :-- | --: | --: |
| 13 | 3.77 s | 409 MB |
| 52 | 11.86 s | 480 MB |
| 104 | 19.23 s | 472 MB |

## Server

Requests one after another against one API process and one worker on the same machine.

| Rows | Upload, until stored | Gate, until decided |
| :-- | --: | --: |
| 10,000 | 0.11 s | 0.85 s |
| 200,000 | 1.18 s | 6.41 s |

Response times, 60 requests each:

| Request | Median | 95th percentile | Size |
| :-- | --: | --: | --: |
| Command center | 52.0 ms | 58.7 ms | 14.3 KB |
| Dataset list | 10.6 ms | 11.8 ms | 1.9 KB |
| Dataset | 8.7 ms | 9.6 ms | 0.9 KB |
| Profile | 5.9 ms | 6.4 ms | 26.2 KB |
| Full analysis result | 13.7 ms | 17.9 ms | 113.2 KB |
| HTML report | 13.1 ms | 15.1 ms | 6.4 KB |

Concurrent load was not measured.

## Compared with release 1.0

600,000 rows, both engines in turns on the same files, 4 runs each, median: 16.6 s for 1.0 and 18.4 s for 1.1, which is
11% more. The time goes into the new checks for relations, placeholders and label leakage. Single runs on this machine differ by up to
28%, so times measured on different days must not be compared.

## What this means in practice

- The default upload limit is 200 MB and 10 million rows. 2,000,000 rows with 13 columns (142.6 MB) took 68 s and 1.1 GB here.
  Larger files were not measured.
- Plan about 1.6 GB for each worker and for each upload that is parsed at the same time (`DS_CONCURRENT_UPLOADS`, 2 by default).
- One worker runs one analysis at a time. Start more workers to run more in parallel; they never share a job.
- Isolation Forest is trained on a bounded sample of rows, as the method prescribes, and then scores every row.

## Environment

|  |  |
| :-- | :-- |
| Processor | Intel(R) Xeon(R) Processor @ 2.30GHz, 2 cores |
| Memory | 7.8 GB |
| System | Linux 6.18.44-fc-v5796 |
| Python | 3.13.18 |
| Packages | numpy 2.5.5, pandas 3.1.2, pyarrow 27.0.0, scipy 1.18.1, scikit-learn 1.10.0 |
| Engine revision | `2656d6f` |

## Reproduce

```bash
python -m benchmarks.performance
python -m benchmarks.release_speed /tmp/release-1.0/backend
DATASENTINEL_API_KEY=... python -m benchmarks.api_latency http://localhost:8000
python -m benchmarks.report
```

Raw data: [`performance_runs.csv`](../benchmarks/results/performance_runs.csv).
