from __future__ import annotations

import gzip
import pickle
from datetime import date
from decimal import Decimal

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from datasentinel_engine.errors import IngestionError, LimitExceededError
from datasentinel_engine.ingestion import IngestLimits, IngestOptions, ingest_file
from datasentinel_engine.ingestion.service import reading_key
from datasentinel_engine.schema import compare_schemas, schema_fingerprint
from datasentinel_engine.types import LogicalType


def types(dataset) -> dict[str, str]:
    return {c.name: c.logical_type.value for c in dataset.table.columns}


def codes(dataset) -> set[str]:
    return {issue.code for issue in dataset.ingest.issues}


def test_types_are_inferred_from_all_values(make):
    d = make(
        "whole,real,flag,day,code,word\n"
        "1,1.5,true,2024-02-29,007,a\n"
        "-2,2,FALSE,2024-03-01T10:00:00Z,120,b\n"
        "+3,1e3,True,2024-03-02 11:30,300,NA\n"
    )
    assert types(d) == {
        "whole": "integer", "real": "float", "flag": "boolean", "day": "datetime", "code": "string", "word": "string",
    }  # fmt: skip
    assert d.table.load("whole").numeric.tolist() == [1, -2, 3]
    assert d.table.load("word").missing.tolist() == [False, False, True]


def test_late_bad_token_is_counted_not_swallowed(make):
    rows = [str(i) for i in range(500)] + ["oops", ""]
    d = make("n,k\n" + "\n".join(f"{v},x" for v in rows) + "\n")
    column = d.table.load("n")
    assert column.logical_type is LogicalType.INTEGER
    assert column.schema.invalid_count == 1
    assert int(column.invalid.sum()) == 1
    assert int(column.missing.sum()) == 1
    assert "unparseable_values" in codes(d)


def test_impossible_date_is_invalid(make):
    d = make("day,k\n" + "2024-01-01,x\n" * 40 + "2024-02-31,x\n")
    assert d.table.load("day").schema.invalid_count == 1


def test_malformed_rows_are_reported_with_line_numbers(make):
    d = make("a,b\n" + "1,2\n" * 30 + "only-one\n" + "1,2,3\n" + "3,4\n")
    assert d.ingest.row_count == 31
    assert d.ingest.malformed_rows == 2
    assert [e["line"] for e in d.ingest.malformed_examples] == [32, 33]
    # Row content may be private, so it must not be kept.
    assert "only-one" not in d.ingest.model_dump_json()


def test_block_size_never_changes_the_result(tmp_path):
    source = tmp_path / "d.csv"
    lines = [f'{i},"note {i}\nsecond line",{i / 7:.6f}' for i in range(12_000)]
    lines[9_000] = "9000,too,many,fields"
    source.write_text("id,note,value\n" + "\n".join(lines) + "\n")
    assert source.stat().st_size > 5 * 65_536
    results = []
    for number, size in enumerate((65_536, 8 << 20)):
        target = tmp_path / f"{number}.parquet"
        limits = IngestLimits(parse_block_bytes=size)
        results.append((ingest_file(source, "d.csv", target, limits=limits), pq.read_table(target)))
    (small, small_table), (large, large_table) = results
    assert small == large
    assert small.row_count == 11_999
    assert small_table.equals(large_table)


def test_mostly_malformed_file_is_refused(make):
    with pytest.raises(IngestionError, match="do not have the 2 fields"):
        make("a,b\n1,2\n1,2\n1\n1\n")


def test_quoted_newlines_and_delimiters(make):
    d = make('a;b\n"x;1\ny";2\nz;3\n')
    assert d.ingest.delimiter == ";"
    assert d.table.head()[0] == {"a": "x;1\ny", "b": 2}


def test_quoted_newline_in_header(make):
    d = make('"a\nb",c\n1,2\n')
    assert d.table.column_names == ["a\nb", "c"]
    assert d.ingest.row_count == 1


def test_duplicate_and_empty_column_names(make):
    d = make("a,a,a__2,\n1,2,3,4\n")
    names = d.table.column_names
    assert len(set(names)) == 4
    assert names[0] == "a"
    assert {"duplicate_column_name", "unnamed_column"} <= codes(d)


@pytest.mark.parametrize("content", [b"", b"\n\n", b"a,b\n", b"a,b\n\n"])
def test_empty_files_are_refused(make, content):
    with pytest.raises(IngestionError) as error:
        make(content)
    assert error.value.code == "empty_file"


@pytest.mark.parametrize(
    "content",
    [
        pickle.dumps({"a": 1}, protocol=4), pickle.dumps([1], protocol=5), gzip.compress(b"a,b\n1,2"),
        b"PK\x03\x04rest", b"PAR1xxxxPAR1", b"MZ\x90\x00", b"%PDF-1.7",
    ],
)  # fmt: skip
def test_disguised_files_are_refused(make, content):
    with pytest.raises(IngestionError) as error:
        make(content)
    assert error.value.code == "format_mismatch"


def test_encodings(make):
    text = "city,n\nMünchen,1\nKöln,2\n"
    with pytest.raises(IngestionError, match="not valid UTF-8"):
        make(text.encode("latin-1"))
    assert make(text.encode("latin-1"), options=IngestOptions(encoding="latin-1")).table.head()[0]["city"] == "München"
    assert make(b"\xef\xbb\xbf" + text.encode()).table.column_names == ["city", "n"]
    with pytest.raises(IngestionError, match="NUL bytes"):
        make(text.encode("utf-16"))
    assert make(text.encode("utf-16"), options=IngestOptions(encoding="utf-16")).ingest.row_count == 2


def test_wrong_extension(tmp_path):
    path = tmp_path / "x"
    path.write_text("a\n1\n")
    with pytest.raises(IngestionError) as error:
        ingest_file(path, "data.pkl", tmp_path / "out")
    assert error.value.code == "unsupported_format"
    with pytest.raises(IngestionError) as error:
        ingest_file(path, "data.parquet", tmp_path / "out")
    assert error.value.code == "format_mismatch"


def test_limits_refuse_instead_of_truncating(tmp_path):
    path = tmp_path / "x.csv"
    path.write_text("a,b\n" + "1,2\n" * 100)
    with pytest.raises(LimitExceededError, match="Nothing was stored"):
        ingest_file(path, "x.csv", tmp_path / "out", limits=IngestLimits(max_rows=99))
    with pytest.raises(LimitExceededError):
        ingest_file(path, "x.csv", tmp_path / "out", limits=IngestLimits(max_columns=1))
    frame = tmp_path / "x.parquet"
    pd.DataFrame({"a": np.zeros(100_000)}).to_parquet(frame)
    with pytest.raises(LimitExceededError, match="expands"):
        ingest_file(frame, "x.parquet", tmp_path / "out", limits=IngestLimits(max_uncompressed_bytes=100))


def test_parquet_types(make):
    table = pa.table(
        {
            "i": pa.array([1, None, 3], pa.int32()),
            "d": pa.array([Decimal("1.10"), None, Decimal("2.50")], pa.decimal128(8, 2)),
            "f": pa.array([1.0, float("nan"), None]),
            "c": pa.array(["a", "b", None]).dictionary_encode(),
            "day": pa.array([date(2024, 1, 1), None, date(2024, 1, 3)]),
            "nested": pa.array([[1], None, [2, 3]]),
        }
    )
    sink = pa.BufferOutputStream()
    pq.write_table(table, sink)
    d = make(sink.getvalue().to_pybytes(), parquet=True)
    assert types(d) == {
        "i": "integer", "d": "float", "f": "float", "c": "string", "day": "datetime", "nested": "unsupported",
    }  # fmt: skip
    # NaN and null both mean "missing" for floats.
    assert d.table.load("f").missing.tolist() == [False, True, True]
    assert d.table.load("nested").missing.tolist() == [False, True, False]


def test_damaged_parquet(make):
    with pytest.raises(IngestionError) as error:
        make(b"PAR1" + b"\x00" * 64 + b"PAR1", parquet=True)
    assert error.value.code == "malformed_parquet"


def test_csv_and_parquet_agree(make):
    frame = pd.DataFrame({"a": [1, 2, 3], "b": [0.5, 1.5, 2.5], "c": ["x", "y", "x"], "d": [True, False, True]})
    csv, parquet = make(frame), make(frame, parquet=True)
    assert schema_fingerprint(csv.table.columns) == schema_fingerprint(parquet.table.columns)
    assert csv.table.row_hashes().tolist() == parquet.table.row_hashes().tolist()


def test_row_hashes_see_differences(make):
    # Missing, zero and empty-looking values must not be confused.
    d = make("a,b\n1,\n,1\n0,0\n1,\n10,1\n1,01x\n")
    hashes = d.table.row_hashes()
    assert len(np.unique(hashes)) == 5
    assert hashes[0] == hashes[3]


def test_head_pages(make):
    d = make(pd.DataFrame({"a": range(10_000)}))
    assert [r["a"] for r in d.table.head(3, offset=4095)] == [4095, 4096, 4097]
    assert d.table.head(5, offset=10_000) == []


def test_schema_comparison(make):
    before = make("a,b,c,d\n1,2,x,1\n").table.columns
    after = make("a,b,c,e\n1.5,x,x,1\n").table.columns
    changes = {(c.kind, c.column): c.severity.value for c in compare_schemas(before, after)}
    assert changes == {
        ("removed", "d"): "high", ("added", "e"): "medium", ("type_changed", "a"): "low", ("type_changed", "b"): "high",
    }  # fmt: skip
    assert compare_schemas(before, before) == []
    assert compare_schemas(before, before[::-1])[0].kind == "reordered"


def test_a_column_can_be_kept_as_it_is_written(make):
    text = "id,label,other\n1,None,None\n2,NA,007\n3, 1.0 ,2\n4,  ,3\n5,True,4\n"
    plain, kept = make(text), make(text, options=IngestOptions(text_columns=["label", "not there"]))
    assert plain.table.load("label").missing.tolist() == [True, True, False, True, False]
    column = kept.table.load("label")
    assert column.arrow.to_pylist() == ["None", "NA", " 1.0 ", None, "True"]
    assert column.logical_type is LogicalType.STRING
    assert not [i for i in kept.ingest.issues if i.column == "label"]
    # Everything else is read as before.
    assert kept.table.load("other").arrow.to_pylist() == plain.table.load("other").arrow.to_pylist()


def test_reading_a_column_as_text_is_another_reading(tmp_path):
    file = tmp_path / "a.csv"
    file.write_text("a,b\n1,2\n")
    keys = [
        reading_key(file, "a.csv", IngestOptions(text_columns=c))
        for c in ([], ["a"], ["b"], ["a", "b"], ["b", "a", "a"])
    ]
    assert (len(set(keys)), keys[3]) == (4, keys[4])
    assert max(map(len, keys)) <= 40
