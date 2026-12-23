# Performance report

<!-- Written by `python -m benchmarks.report`. Do not edit by hand. -->

Measured with `python -m benchmarks.performance` on a small two-core cloud machine. Each run is a fresh process, repeated
3 times. Every row is analysed: nothing is sampled or cut off without saying so.

## Analysis engine

A full analysis reads the CSV file, profiles it, checks a contract, compares it with a reference of the same size,
looks for anomalies and decides. 13 columns.

| Size | Rows | File | Time (median) | Range, s | Rows per second | Peak memory |
| :-- | --: | --: | --: | --: | --: | --: |
| small | 10,000 | 0.7 MB | 0.41 s | 0.41–0.41 | 24,491 | 288 MB |
| – | 50,000 | 3.5 MB | 1.29 s | 1.28–1.29 | 38,774 | 366 MB |
| medium | 200,000 | 14.1 MB | 4.41 s | 4.40–4.42 | 45,322 | 432 MB |
| – | 600,000 | 42.4 MB | 12.89 s | 12.61–12.99 | 46,545 | 583 MB |
| large | 2,000,000 | 142.6 MB | 46.99 s | 45.86–47.12 | 42,564 | 1,101 MB |

Peak memory is that of the whole process. Python with its libraries takes 203 MB before any data is loaded.

![Time per stage and peak memory by number of rows](images/benchmarks/scaling.svg)

Seconds per stage, median:

| Rows | Ingestion | Profile | Contract | Drift | Anomalies | Gate |
| :-- | --: | --: | --: | --: | --: | --: |
| 10,000 | 0.062 | 0.037 | 0.008 | 0.048 | 0.251 | 0.001 |
| 50,000 | 0.259 | 0.139 | 0.028 | 0.162 | 0.695 | 0.001 |
| 200,000 | 1.014 | 0.541 | 0.112 | 0.653 | 2.090 | 0.001 |
| 600,000 | 2.929 | 1.708 | 0.348 | 2.161 | 5.713 | 0.001 |
| 2,000,000 | 9.686 | 6.185 | 1.182 | 10.217 | 18.821 | 0.001 |

### Scaling

The exponent of time against rows, fitted from 50,000 rows upwards. 1.0 means twice the rows take twice the time.

| Stage | Exponent |
| :-- | --: |
| Ingestion | 0.98 |
| Profile | 1.03 |
| Contract | 1.02 |
| Drift | 1.12 |
| Anomalies | 0.89 |

Columns are read one at a time, so memory grows with the rows of the widest stage and much less with the number of columns:

| Columns (100,000 rows) | Time (median) | Peak memory |
| :-- | --: | --: |
| 13 | 2.30 s | 405 MB |
| 52 | 6.41 s | 434 MB |
| 104 | 12.19 s | 445 MB |

## Server

Requests one after another against one API process and one worker on the same machine.

| Rows | Upload, until stored | Gate, until decided |
| :-- | --: | --: |
| 10,000 | 0.11 s | 0.85 s |
| 200,000 | 1.08 s | 4.07 s |

Response times, 60 requests each:

| Request | Median | 95th percentile | Size |
| :-- | --: | --: | --: |
| Command center | 41.1 ms | 42.9 ms | 14.0 KB |
| Dataset list | 8.6 ms | 9.8 ms | 1.9 KB |
| Dataset | 6.8 ms | 7.3 ms | 0.9 KB |
| Profile | 5.1 ms | 5.6 ms | 23.8 KB |
| Full analysis result | 11.4 ms | 11.8 ms | 127.9 KB |
| HTML report | 10.8 ms | 12.0 ms | 5.5 KB |

Concurrent load was not measured.

## What this means in practice

- The default upload limit is 200 MB and 10 million rows. 2,000,000 rows with 13 columns (142.6 MB) took 47 s and 1.1 GB here.
  Larger files were not measured.
- Plan about 1.6 GB for each worker and for each upload that is parsed at the same time (`DS_CONCURRENT_UPLOADS`, 2 by default).
- One worker runs one analysis at a time. Start more workers to run more in parallel; they never share a job.
- Isolation Forest is trained on a bounded sample of rows, as the method prescribes, and then scores every row.

## Environment

|  |  |
| :-- | :-- |
| Processor | Intel(R) Xeon(R) Processor @ 2.30GHz, 2 cores |
| Memory | 7.8 GB |
| System | Linux 6.18.44-fc-v5705 |
| Python | 3.13.18 |
| Packages | numpy 2.5.5, pandas 3.1.2, pyarrow 27.0.0, scipy 1.18.1, scikit-learn 1.10.0 |
| Engine revision | `691220a` |

## Reproduce

```bash
python -m benchmarks.performance
DATASENTINEL_API_KEY=... python -m benchmarks.api_latency http://localhost:8000
python -m benchmarks.report
```

Raw data: [`performance_runs.csv`](../benchmarks/results/performance_runs.csv).
