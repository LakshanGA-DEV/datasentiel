"""Turn an untrusted upload into a typed columnar copy.

Steps for CSV: check the bytes, parse every row as text, infer types over all
values, write typed Parquet. Steps for Parquet: check the footer against the
limits *before* decoding any data, then normalise the column types.
"""

from __future__ import annotations

import codecs
import csv
import hashlib
import io
import tempfile
from collections import Counter
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pacsv
import pyarrow.parquet as pq
from pydantic import Field

from ..errors import IngestionError, LimitExceededError
from ..types import LogicalType, Model, Severity
from . import inference
from .table import ColumnSchema

ROW_GROUP_ROWS = 131_072
_DELIMITERS = [",", ";", "\t", "|"]
_ENCODINGS = {"utf-8", "utf-8-sig", "latin-1", "cp1252", "utf-16"}
_BINARY_SIGNATURES = {
    b"PAR1": "a Parquet file",
    b"PK\x03\x04": "a ZIP or Excel file",
    b"\x1f\x8b": "a gzip archive",
    b"%PDF": "a PDF file",
    b"\x80\x04": "a pickle file",
    b"\x80\x05": "a pickle file",
    b"MZ": "an executable",
    b"\x7fELF": "an executable",
}


class IngestLimits(Model):
    max_rows: int = 10_000_000
    max_columns: int = 1_000
    max_uncompressed_bytes: int = 4 * 1024**3
    #: Refuse the file when more than this share of its rows is malformed.
    max_malformed_fraction: float = 0.10
    #: CSV files are parsed in blocks of this size, so memory does not grow with the file.
    parse_block_bytes: int = Field(default=8 << 20, ge=1 << 16)


class IngestOptions(Model):
    encoding: str = "utf-8"
    delimiter: str | None = Field(default=None, description="Detected when omitted.")
    type_threshold: float = Field(default=0.95, ge=0.5, le=1.0)
    #: CSV columns that are kept exactly as they are written. Only an empty cell is missing there, so `None`, `007`,
    #: `True` and `1.0` stay what they are. Meant for labels. Names that the file does not have are ignored.
    text_columns: list[str] = Field(default_factory=list, max_length=1_000)


class IngestIssue(Model):
    """Something ingestion noticed. Never raised silently, always stored."""

    code: str
    severity: Severity
    message: str
    column: str | None = None
    count: int = 0


class IngestResult(Model):
    file_format: str
    encoding: str | None
    delimiter: str | None
    row_count: int
    malformed_rows: int
    malformed_examples: list[dict[str, int | None]]
    columns: list[ColumnSchema]
    issues: list[IngestIssue]


def ingest_file(
    source: Path,
    filename: str,
    destination: Path,
    *,
    options: IngestOptions | None = None,
    limits: IngestLimits | None = None,
) -> IngestResult:
    """Validate ``source`` and write its columnar copy to ``destination``."""
    options = options or IngestOptions()
    limits = limits or IngestLimits()
    suffix = Path(filename).suffix.lower()
    if source.stat().st_size == 0:
        raise IngestionError("The file is empty.", code="empty_file")
    with source.open("rb") as handle:
        head = handle.read(8)
        handle.seek(-min(4, source.stat().st_size), io.SEEK_END)
        tail = handle.read(4)
    if suffix == ".parquet":
        if head[:4] != b"PAR1" or tail != b"PAR1":
            raise IngestionError("The file is named .parquet but its content is not Parquet.", code="format_mismatch")
        return _ingest_parquet(source, destination, limits)
    if suffix == ".csv":
        for signature, label in _BINARY_SIGNATURES.items():
            if head.startswith(signature):
                raise IngestionError(
                    f"The file is named .csv but its content looks like {label}.", code="format_mismatch"
                )
        return _ingest_csv(source, destination, options, limits)
    raise IngestionError(
        f"Unsupported file type '{suffix or filename}'. Upload a .csv or .parquet file.",
        code="unsupported_format",
    )


# --------------------------------------------------------------------- CSV


def _check_encoding(source: Path, encoding: str) -> None:
    decoder = codecs.getincrementaldecoder(encoding)()
    offset = 0
    with source.open("rb") as handle:
        while True:
            chunk = handle.read(1 << 20)
            if encoding != "utf-16" and b"\x00" in chunk:
                raise IngestionError(
                    "The file contains NUL bytes. It is either binary or UTF-16; "
                    "for UTF-16 text choose the 'utf-16' encoding.",
                    code="invalid_encoding",
                )
            try:
                decoder.decode(chunk, final=not chunk)
            except UnicodeDecodeError as error:
                raise IngestionError(
                    f"The file is not valid {encoding.upper()} (first problem near byte "
                    f"{offset + error.start}). Save it as UTF-8 or choose another encoding.",
                    code="invalid_encoding",
                ) from None
            if not chunk:
                return
            offset += len(chunk)


def _read_header(source: Path, encoding: str, delimiter: str | None) -> tuple[list[str], str, int]:
    with source.open("r", encoding=encoding, newline="") as handle:
        first = ""
        for line in handle:
            first = line
            if line.strip():
                break
        if not first.strip():
            raise IngestionError("The file has no header row.", code="empty_file")
        if delimiter is None:
            best = max(_DELIMITERS, key=lambda d: len(next(csv.reader([first], delimiter=d), [])))
            fields = len(next(csv.reader([first], delimiter=best), []))
            delimiter = best if fields > 1 else ","
        handle.seek(0)
        reader = csv.reader(handle, delimiter=delimiter)
        for header in reader:
            if header:
                break
        lines = reader.line_num
    return [name.strip().lstrip("\ufeff") for name in header], delimiter, lines


def reading_key(source: Path, filename: str, options: IngestOptions) -> str:
    """How a file would be read. The same bytes read another way are another version."""
    if Path(filename).suffix.lower() != ".csv":
        return "parquet"
    encoding = options.encoding.lower()
    delimiter = options.delimiter
    if delimiter is None:
        try:
            delimiter = _read_header(source, "utf-8-sig" if encoding == "utf-8" else encoding, None)[1]
        except (IngestionError, csv.Error, UnicodeError, LookupError):
            delimiter = ""  # Ingestion will explain what is wrong with the file.
    key = f"{encoding}|{delimiter}"
    if options.text_columns:
        names = "\0".join(sorted(set(options.text_columns)))
        key += f"|text:{hashlib.sha256(names.encode()).hexdigest()[:12]}"
    return key


def _unique_names(header: list[str]) -> tuple[list[str], list[IngestIssue], dict[str, str]]:
    issues: list[IngestIssue] = []
    originals: dict[str, str] = {}
    taken = set(header)
    seen: Counter[str] = Counter()
    result = []
    for position, name in enumerate(header, start=1):
        unique = name
        if not name:
            unique = f"column_{position}"
            while unique in taken:
                unique += "_"
            issues.append(
                IngestIssue(
                    code="unnamed_column",
                    severity=Severity.MEDIUM,
                    column=unique,
                    count=1,
                    message=f"Column {position} has no name in the file. It is shown as '{unique}'.",
                )
            )
            originals[unique] = ""
        elif seen[name]:
            suffix = seen[name] + 1
            unique = f"{name}__{suffix}"
            while unique in taken:
                suffix += 1
                unique = f"{name}__{suffix}"
            issues.append(
                IngestIssue(
                    code="duplicate_column_name",
                    severity=Severity.HIGH,
                    column=unique,
                    count=1,
                    message=f"The name '{name}' appears more than once. Occurrence {seen[name] + 1} "
                    f"is kept as '{unique}'.",
                )
            )
            originals[unique] = name
        seen[name] += 1
        taken.add(unique)
        result.append(unique)
    return result, issues, originals


def _ingest_csv(source: Path, destination: Path, options: IngestOptions, limits: IngestLimits) -> IngestResult:
    encoding = options.encoding.lower()
    if encoding not in _ENCODINGS:
        raise IngestionError(f"Unsupported encoding '{options.encoding}'.", code="invalid_encoding")
    if options.delimiter is not None and options.delimiter not in _DELIMITERS:
        raise IngestionError("The delimiter must be a comma, semicolon, tab or pipe.", code="invalid_delimiter")
    if encoding == "utf-8":
        encoding = "utf-8-sig"  # Accepts files with and without a BOM.
    _check_encoding(source, encoding)
    try:
        header, delimiter, header_lines = _read_header(source, encoding, options.delimiter)
    except csv.Error as error:
        raise IngestionError(f"The header row could not be read: {error}.", code="malformed_header") from None
    if len(header) > limits.max_columns:
        raise LimitExceededError(
            f"The file has {len(header):,} columns; this server accepts up to {limits.max_columns:,}."
        )
    names, issues, originals = _unique_names(header)

    malformed: list[dict[str, int | None]] = []
    malformed_total = 0

    def on_invalid(row: pacsv.InvalidRow) -> str:
        # Only the position is kept. The row's content may be sensitive.
        nonlocal malformed_total
        malformed_total += 1
        if len(malformed) < 20:
            malformed.append({"line": row.number, "expected": row.expected_columns, "found": row.actual_columns})
        return "skip"

    with tempfile.TemporaryDirectory(dir=destination.parent) as workspace:
        text_path = Path(workspace) / "text.parquet"
        row_count = 0
        schema = pa.schema([(name, pa.string()) for name in names])
        try:
            reader = pacsv.open_csv(
                source,
                read_options=pacsv.ReadOptions(
                    use_threads=False,
                    block_size=limits.parse_block_bytes,
                    column_names=names,
                    skip_rows=header_lines,
                    encoding="utf-8" if encoding == "utf-8-sig" else encoding,
                ),
                parse_options=pacsv.ParseOptions(
                    delimiter=delimiter, newlines_in_values=True, invalid_row_handler=on_invalid
                ),
                convert_options=pacsv.ConvertOptions(
                    column_types=dict.fromkeys(names, pa.string()), strings_can_be_null=False
                ),
            )
            with pq.ParquetWriter(text_path, schema, compression="lz4") as writer:
                for batch in reader:
                    row_count += batch.num_rows
                    if row_count > limits.max_rows:
                        raise LimitExceededError(
                            f"The file has more than {limits.max_rows:,} rows, the limit of this server. "
                            "Nothing was stored. Split the file or raise DS_MAX_ROWS."
                        )
                    if batch.num_rows:
                        writer.write_table(pa.Table.from_batches([batch]), row_group_size=ROW_GROUP_ROWS)
        except pa.ArrowInvalid as error:
            if "Empty CSV" not in str(error):
                raise IngestionError(
                    "The CSV could not be parsed. Check for unbalanced quotes.", code="malformed_csv"
                ) from None

        total = row_count + malformed_total
        if row_count == 0:
            if malformed_total:
                raise IngestionError(
                    f"All {malformed_total:,} data rows are malformed: they do not have {len(names)} fields.",
                    code="malformed_csv",
                )
            raise IngestionError("The file has a header but no data rows.", code="empty_file")
        if malformed_total / total > limits.max_malformed_fraction:
            raise IngestionError(
                f"{malformed_total:,} of {total:,} rows ({malformed_total / total:.1%}) do not have the "
                f"{len(names)} fields the header promises. The first is on line {malformed[0]['line']}.",
                code="malformed_csv",
            )
        if malformed_total:
            issues.append(
                IngestIssue(
                    code="malformed_rows",
                    severity=Severity.HIGH,
                    count=malformed_total,
                    message=f"{malformed_total:,} of {total:,} rows have the wrong number of fields and "
                    "were left out of the analysis.",
                )
            )
        columns = _write_typed_copy(text_path, destination, names, originals, options, issues)

    return IngestResult(
        file_format="csv",
        encoding="utf-8" if encoding == "utf-8-sig" else encoding,
        delimiter=delimiter,
        row_count=row_count,
        malformed_rows=malformed_total,
        malformed_examples=malformed,
        columns=columns,
        issues=issues,
    )


def _write_typed_copy(
    text_path: Path,
    destination: Path,
    names: list[str],
    originals: dict[str, str],
    options: IngestOptions,
    issues: list[IngestIssue],
) -> list[ColumnSchema]:
    source = pq.ParquetFile(text_path)
    columns: list[ColumnSchema] = []
    verbatim = set(options.text_columns)

    def read(array: pa.ChunkedArray, name: str) -> pa.ChunkedArray:
        if name in verbatim:
            return pc.if_else(pc.equal(pc.utf8_trim_whitespace(array), ""), pa.scalar(None, pa.string()), array)
        return inference.normalise_nulls(array)

    for name in names:
        array = read(source.read(columns=[name]).column(0), name)
        kind, invalid = (
            (LogicalType.STRING, 0) if name in verbatim else inference.infer_type(array, options.type_threshold)
        )
        if name in verbatim:
            pass  # Whoever asked for the text knows that it may look like numbers.
        elif invalid:
            issues.append(
                IngestIssue(
                    code="unparseable_values",
                    severity=Severity.MEDIUM,
                    column=name,
                    count=invalid,
                    message=f"{invalid:,} values in '{name}' cannot be read as {kind.value}.",
                )
            )
        elif kind is LogicalType.STRING and 0.5 <= inference.numeric_share(array) < options.type_threshold:
            issues.append(
                IngestIssue(
                    code="mixed_types",
                    severity=Severity.MEDIUM,
                    column=name,
                    count=len(array) - array.null_count,
                    message=f"'{name}' mixes numbers and text, so it is treated as text.",
                )
            )
        columns.append(
            ColumnSchema(
                name=name,
                logical_type=kind,
                physical_type=str(pa.string() if invalid else inference.PHYSICAL_TYPES[kind]),
                nullable=array.null_count > 0,
                invalid_count=invalid,
                all_missing=array.null_count == len(array),
                original_name=originals.get(name),
            )
        )

    def target(column: ColumnSchema) -> pa.DataType:
        return pa.string() if column.invalid_count else inference.PHYSICAL_TYPES[column.logical_type]

    schema = pa.schema([(column.name, target(column)) for column in columns])
    with pq.ParquetWriter(destination, schema, compression="zstd") as writer:
        for group in range(source.num_row_groups):
            table = source.read_row_group(group)
            arrays = []
            for column in columns:
                array = read(table.column(column.name), column.name)
                if not column.invalid_count:
                    array = inference.convert(array, column.logical_type)
                arrays.append(array.cast(target(column)))
            writer.write_table(pa.table(arrays, schema=schema))
    return columns


# ----------------------------------------------------------------- Parquet


def _logical(kind: pa.DataType) -> LogicalType:
    if pa.types.is_dictionary(kind):
        kind = kind.value_type
    if pa.types.is_boolean(kind):
        return LogicalType.BOOLEAN
    if pa.types.is_integer(kind):
        return LogicalType.INTEGER
    if pa.types.is_floating(kind) or pa.types.is_decimal(kind):
        return LogicalType.FLOAT
    if pa.types.is_timestamp(kind) or pa.types.is_date(kind):
        return LogicalType.DATETIME
    if pa.types.is_string(kind) or pa.types.is_large_string(kind) or pa.types.is_string_view(kind):
        return LogicalType.STRING
    return LogicalType.UNSUPPORTED


def _normalise(array: pa.ChunkedArray, kind: LogicalType) -> pa.ChunkedArray:
    if kind is LogicalType.UNSUPPORTED:
        # Nested and binary values are not analysed; only their presence is.
        return pc.if_else(pc.is_null(array), pa.scalar(None, pa.string()), pa.scalar("<unsupported>"))
    if pa.types.is_dictionary(array.type):
        array = array.cast(array.type.value_type)
    if kind is LogicalType.DATETIME:
        if pa.types.is_date(array.type):
            array = array.cast(pa.timestamp("us"))
        if array.type.tz is None:
            array = pc.assume_timezone(array.cast(pa.timestamp("us"), safe=False), "UTC")
        return array.cast(pa.timestamp("us", tz="UTC"), safe=False)
    if kind is LogicalType.INTEGER and pa.types.is_uint64(array.type):
        return array.cast(pa.int64())
    return array.cast(inference.PHYSICAL_TYPES[kind])


def _ingest_parquet(source: Path, destination: Path, limits: IngestLimits) -> IngestResult:
    try:
        file = pq.ParquetFile(source)
        metadata = file.metadata
        arrow_schema = file.schema_arrow
    except (pa.ArrowException, OSError, ValueError):
        raise IngestionError(
            "The Parquet footer cannot be read. The file is damaged.", code="malformed_parquet"
        ) from None

    if metadata.num_rows == 0 or len(arrow_schema) == 0:
        raise IngestionError("The file has no data rows.", code="empty_file")
    if metadata.num_rows > limits.max_rows:
        raise LimitExceededError(
            f"The file has {metadata.num_rows:,} rows; this server accepts up to {limits.max_rows:,}. "
            "Nothing was stored."
        )
    if len(arrow_schema) > limits.max_columns:
        raise LimitExceededError(
            f"The file has {len(arrow_schema):,} columns; this server accepts up to {limits.max_columns:,}."
        )
    expanded = sum(metadata.row_group(i).total_byte_size for i in range(metadata.num_row_groups))
    if expanded > limits.max_uncompressed_bytes:
        raise LimitExceededError(
            f"The file expands to {expanded / 1024**3:.1f} GiB, above the limit of "
            f"{limits.max_uncompressed_bytes / 1024**3:.1f} GiB."
        )

    names, issues, originals = _unique_names([str(name) for name in arrow_schema.names])
    kinds = [_logical(field.type) for field in arrow_schema]
    for name, kind, field in zip(names, kinds, arrow_schema, strict=True):
        if kind is LogicalType.UNSUPPORTED:
            issues.append(
                IngestIssue(
                    code="unsupported_type",
                    severity=Severity.LOW,
                    column=name,
                    count=metadata.num_rows,
                    message=f"'{name}' has type {field.type}. Only its missing values are checked.",
                )
            )
    schema = pa.schema(
        [
            (name, pa.string() if kind is LogicalType.UNSUPPORTED else inference.PHYSICAL_TYPES[kind])
            for name, kind in zip(names, kinds, strict=True)
        ]
    )
    nulls = Counter[str]()
    try:
        with pq.ParquetWriter(destination, schema, compression="zstd") as writer:
            for batch in file.iter_batches(batch_size=ROW_GROUP_ROWS):
                arrays = []
                for position, (name, kind) in enumerate(zip(names, kinds, strict=True)):
                    array = _normalise(pa.chunked_array([batch.column(position)]), kind)
                    nulls[name] += array.null_count
                    arrays.append(array)
                writer.write_table(pa.table(arrays, schema=schema))
    except (pa.ArrowException, OSError):
        destination.unlink(missing_ok=True)
        raise IngestionError(
            "The Parquet data cannot be decoded. The file is damaged or a value does not fit its type.",
            code="malformed_parquet",
        ) from None

    return IngestResult(
        file_format="parquet",
        encoding=None,
        delimiter=None,
        row_count=metadata.num_rows,
        malformed_rows=0,
        malformed_examples=[],
        columns=[
            ColumnSchema(
                name=name,
                logical_type=kind,
                physical_type=str(field.type),
                nullable=nulls[name] > 0,
                all_missing=nulls[name] == metadata.num_rows,
                original_name=originals.get(name),
            )
            for name, kind, field in zip(names, kinds, arrow_schema, strict=True)
        ],
        issues=issues,
    )
