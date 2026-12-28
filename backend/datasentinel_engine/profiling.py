"""Column and dataset profiling. Every statistic uses all rows, no sampling."""

from __future__ import annotations

import re
from collections import defaultdict

import numpy as np

from .ingestion.inference import looks_formatted, personal_data
from .ingestion.table import ColumnData, Table
from .leakage import LeakageHint, find_leakage
from .placeholders import Placeholder, find_placeholders, placeholder_rows
from .relationships import Relationships, measure_relationships
from .types import LogicalType, Model, clip_text, finite

#: Raised when a profile gains or changes a measurement, so that stored ones are computed again.
PROFILE_VERSION = 2

QUANTILES = (0.01, 0.05, 0.25, 0.5, 0.75, 0.95, 0.99)


class Bin(Model):
    lower: float
    upper: float
    count: int


class CategoryCount(Model):
    value: str
    count: int
    fraction: float


class NumericStats(Model):
    mean: float | None
    median: float | None
    std: float | None
    min: float | None
    max: float | None
    quantiles: dict[str, float | None]
    iqr: float | None
    skewness: float | None
    excess_kurtosis: float | None
    zeros: int
    negatives: int
    infinite: int
    #: Values outside Tukey's 1.5 x IQR fences. An observation, not an error.
    outlier_count: int
    outlier_lower_fence: float | None
    outlier_upper_fence: float | None
    shape: str
    histogram: list[Bin]
    #: Values left out of the histogram because they are far in the tails.
    histogram_below: int
    histogram_above: int


class CategoricalStats(Model):
    top_values: list[CategoryCount]
    other_count: int
    rare_categories: int
    rare_threshold: float
    min_length: int | None
    max_length: int | None
    #: Values that differ from a more common value only by case or spacing.
    inconsistent_count: int
    inconsistent_examples: list[list[str]]
    #: Pairs [rare value, common value] that differ by one letter.
    possible_typos: list[list[str]] = []


class DatetimeStats(Model):
    min: str | None
    max: str | None
    span_days: float | None


class ColumnProfile(Model):
    name: str
    logical_type: LogicalType
    physical_type: str
    count: int
    missing_count: int
    missing_fraction: float
    invalid_count: int
    invalid_examples: list[str]
    unique_count: int
    unique_fraction: float
    is_constant: bool
    is_potential_identifier: bool
    memory_bytes: int
    numeric: NumericStats | None = None
    categorical: CategoricalStats | None = None
    datetime: DatetimeStats | None = None
    #: Values that stand for "missing" but look like data.
    placeholders: list[Placeholder] = []
    #: Range of a numeric column without its certain placeholders.
    usual_min: float | None = None
    usual_max: float | None = None
    #: What keeps a text column from being read as numbers or dates.
    formatted_as: str | None = None
    #: Kind of personal data the format suggests, such as e-mail addresses.
    personal_data: str | None = None

    @property
    def hidden_missing(self) -> int:
        """Values that are certain placeholders, so missing in all but name."""
        return sum(p.count for p in self.placeholders if p.certain)


class Observation(Model):
    """Something worth knowing. Observations never fail a dataset."""

    code: str
    column: str | None
    message: str


class DatasetProfile(Model):
    row_count: int
    column_count: int
    memory_bytes: int
    missing_cells: int
    missing_fraction: float
    rows_with_missing: int
    duplicate_rows: int
    duplicate_fraction: float
    type_counts: dict[str, int]
    constant_columns: list[str]
    potential_identifiers: list[str]
    target_column: str | None
    class_distribution: list[CategoryCount] | None
    class_imbalance_ratio: float | None
    columns: list[ColumnProfile]
    observations: list[Observation]
    relationships: Relationships | None = None
    #: Columns that give the label away.
    leakage: list[LeakageHint] = []
    version: int = 1


def skewness(values: np.ndarray) -> float | None:
    """Adjusted Fisher-Pearson skewness (the G1 estimator)."""
    n = len(values)
    if n < 3:
        return None
    centred = values - values.mean()
    m2 = float(np.mean(centred**2))
    if m2 <= _tiny(values):
        return None
    g1 = float(np.mean(centred**3)) / m2**1.5
    return finite(g1 * np.sqrt(n * (n - 1)) / (n - 2))


def excess_kurtosis(values: np.ndarray) -> float | None:
    """Bias-adjusted excess kurtosis (the G2 estimator); 0 for a normal."""
    n = len(values)
    if n < 4:
        return None
    centred = values - values.mean()
    m2 = float(np.mean(centred**2))
    if m2 <= _tiny(values):
        return None
    g2 = float(np.mean(centred**4)) / m2**2 - 3
    return finite((n - 1) / ((n - 2) * (n - 3)) * ((n + 1) * g2 + 6))


def _tiny(values: np.ndarray) -> float:
    """Variance below this is rounding noise, not spread."""
    return float((np.finfo(float).eps * max(1.0, np.abs(values).max())) ** 2)


def _histogram(values: np.ndarray) -> tuple[list[Bin], int, int]:
    low, high = np.quantile(values, [0.005, 0.995])
    full_low, full_high = values.min(), values.max()
    # Clip only when the tails would flatten the picture.
    if high > low and (full_high - full_low) > 3 * (high - low):
        lower, upper = low, high
    else:
        lower, upper = full_low, full_high
    if lower == upper:
        return [Bin(lower=float(lower), upper=float(upper), count=int(np.sum(values == lower)))], 0, 0
    inside = values[(values >= lower) & (values <= upper)]
    distinct = np.unique(inside)
    bins = min(40, max(5, int(np.sqrt(len(inside)))))
    if np.all(distinct == np.round(distinct)) and upper - lower <= 40:
        edges = np.arange(np.floor(lower) - 0.5, np.ceil(upper) + 1.5)
    else:
        edges = np.linspace(lower, upper, bins + 1)
    counts, edges = np.histogram(inside, bins=edges)
    return (
        [
            Bin(lower=float(a), upper=float(b), count=int(c))
            for a, b, c in zip(edges[:-1], edges[1:], counts, strict=True)
        ],
        int(np.sum(values < lower)),
        int(np.sum(values > upper)),
    )


def _shape(skew: float | None, kurtosis: float | None, unique: int) -> str:
    if unique <= 1:
        return "constant"
    if unique <= 10:
        return "discrete"
    if skew is None or kurtosis is None:
        return "undetermined"
    if skew > 1:
        return "right-skewed"
    if skew < -1:
        return "left-skewed"
    return "heavy-tailed" if kurtosis > 3 else "roughly symmetric"


def _numeric_stats(column: ColumnData, unique: int) -> NumericStats:
    raw = column.numeric[column.usable]
    infinite = int(np.isinf(raw).sum())
    values = raw[np.isfinite(raw)]
    if len(values) == 0:
        return NumericStats(
            mean=None, median=None, std=None, min=None, max=None, quantiles={}, iqr=None, skewness=None,
            excess_kurtosis=None, zeros=0, negatives=0, infinite=infinite, outlier_count=0,
            outlier_lower_fence=None, outlier_upper_fence=None, shape="empty", histogram=[],
            histogram_below=0, histogram_above=0,
        )  # fmt: skip
    quantiles = np.quantile(values, QUANTILES)
    q1, median, q3 = quantiles[2], quantiles[3], quantiles[4]
    iqr = q3 - q1
    lower, upper = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    skew, kurtosis = skewness(values), excess_kurtosis(values)
    histogram, below, above = _histogram(values)
    return NumericStats(
        mean=finite(values.mean()),
        median=finite(median),
        std=finite(values.std(ddof=1)) if len(values) > 1 else None,
        min=finite(values.min()),
        max=finite(values.max()),
        quantiles={f"p{q * 100:g}": finite(v) for q, v in zip(QUANTILES, quantiles, strict=True)},
        iqr=finite(iqr),
        skewness=skew,
        excess_kurtosis=kurtosis,
        zeros=int(np.sum(values == 0)),
        negatives=int(np.sum(values < 0)),
        infinite=infinite,
        # With a zero IQR every other value would be "outside"; say nothing.
        outlier_count=int(np.sum((values < lower) | (values > upper))) if iqr > 0 else 0,
        outlier_lower_fence=finite(lower) if iqr > 0 else None,
        outlier_upper_fence=finite(upper) if iqr > 0 else None,
        shape=_shape(skew, kurtosis, unique),
        histogram=histogram,
        histogram_below=below,
        histogram_above=above,
    )


def find_spelling_variants(counts: dict[str, int]) -> tuple[int, list[list[str]]]:
    """Find values equal to a more common one after folding case and spaces."""
    groups: dict[str, list[tuple[int, str]]] = defaultdict(list)
    for value, count in counts.items():
        groups[re.sub(r"\s+", " ", value.strip()).casefold()].append((count, value))
    total, examples = 0, []
    for variants in groups.values():
        if len(variants) > 1:
            variants.sort(key=lambda item: (-item[0], item[1]))
            total += sum(count for count, _ in variants[1:])
            examples.append([str(clip_text(value)) for _, value in variants[:4]])
    return total, examples[:5]


def _one_edit_apart(a: str, b: str) -> bool:
    """One letter added, dropped, replaced, or two neighbours swapped."""
    if len(a) > len(b):
        a, b = b, a
    if len(b) - len(a) > 1:
        return False
    start = 0
    while start < len(a) and a[start] == b[start]:
        start += 1
    if len(a) == len(b):
        rest_a, rest_b = a[start:], b[start:]
        swapped = len(rest_a) > 1 and rest_a[0] == rest_b[1] and rest_a[1] == rest_b[0] and rest_a[2:] == rest_b[2:]
        return rest_a[1:] == rest_b[1:] or swapped
    return a[start:] == b[start + 1 :]


def find_typos(counts: dict[str, int]) -> list[list[str]]:
    """Rare words one letter away from a much more common one, such as Californa."""
    words = {v: c for v, c in counts.items() if len(v) >= 6 and v.replace(" ", "").replace("-", "").isalpha()}
    if len(words) > 300:
        return []
    total = sum(counts.values())
    found = []
    for rare, count in words.items():
        if count > 0.01 * total:
            continue
        for common, more in words.items():
            if more >= 20 * count and _one_edit_apart(rare.casefold(), common.casefold()):
                found.append([str(clip_text(rare)), str(clip_text(common))])
                break
    return sorted(found)[:10]


def _categorical_stats(column: ColumnData, rare_threshold: float = 0.01) -> CategoricalStats:
    counts = column.value_counts
    total = int(counts.sum())
    lengths = [len(value) for value in counts.index]
    # Free text and identifiers have no meaningful spelling variants.
    looks_categorical = total > 0 and len(counts) <= max(50, 0.2 * total)
    inconsistent, examples = (
        find_spelling_variants(dict(zip(counts.index, counts.tolist(), strict=True))) if looks_categorical else (0, [])
    )
    typos = find_typos(dict(zip(counts.index, counts.tolist(), strict=True))) if looks_categorical else []
    top = counts.head(20)
    return CategoricalStats(
        top_values=[
            CategoryCount(value=str(clip_text(v)), count=int(c), fraction=int(c) / total) for v, c in top.items()
        ],
        other_count=total - int(top.sum()),
        rare_categories=int((counts < rare_threshold * total).sum()) if total else 0,
        rare_threshold=rare_threshold,
        min_length=min(lengths, default=None),
        max_length=max(lengths, default=None),
        inconsistent_count=inconsistent,
        inconsistent_examples=examples,
        possible_typos=typos,
    )


_ID_NAME = re.compile(r"(^|[_\s.-])(id|key|uuid|guid|index)$", re.IGNORECASE)
_ID_CAMEL = re.compile(r"[a-z0-9](Id|ID|Key|Uuid|UUID|Guid|GUID)$")


def _is_identifier(column: ColumnData, unique: int, present: int) -> bool:
    """Different on every row. A few repeats are allowed where the name or the
    numbering says "identifier": those repeats are exactly what one wants to see."""
    if present < 20 or unique < 0.95 * present:
        return False
    named = bool(_ID_NAME.search(column.name) or _ID_CAMEL.search(column.name))
    if column.logical_type is LogicalType.STRING:
        return unique == present or named
    if column.logical_type is LogicalType.INTEGER:
        values = column.numeric[column.usable]
        dense = values.max() - values.min() + 1 <= 1.5 * present
        return bool(dense or named)
    return False


def profile_column(column: ColumnData) -> ColumnProfile:
    total = len(column)
    missing = int(column.missing.sum())
    invalid = int(column.invalid.sum())
    present = total - missing
    unique = column.distinct_count()
    kind = column.logical_type
    examples: list[str] = []
    if invalid:
        raw = column.arrow.filter(column.invalid).slice(0, 200).unique().to_pylist()
        examples = [str(clip_text(value, 40)) for value in raw[:5]]
    result = ColumnProfile(
        name=column.name,
        logical_type=kind,
        physical_type=column.schema.physical_type,
        count=total,
        missing_count=missing,
        missing_fraction=missing / total if total else 0.0,
        invalid_count=invalid,
        invalid_examples=examples,
        unique_count=unique,
        unique_fraction=unique / present if present else 0.0,
        is_constant=present > 0 and unique == 1,
        is_potential_identifier=_is_identifier(column, unique, present),
        memory_bytes=column.arrow.nbytes,
    )
    result.placeholders = find_placeholders(column)
    if kind.is_numeric:
        result.numeric = _numeric_stats(column, unique)
        hidden = placeholder_rows(column, [p for p in result.placeholders if p.certain])
        real = column.numeric[np.isfinite(column.numeric) & ~hidden]
        if len(real):
            result.usual_min, result.usual_max = finite(real.min()), finite(real.max())
    elif kind.is_categorical:
        result.categorical = _categorical_stats(column)
        if kind is LogicalType.STRING:
            result.formatted_as = looks_formatted(column.text)
    if kind is LogicalType.STRING or (kind is LogicalType.INTEGER and (result.usual_min or 0) >= 1e12):
        result.personal_data = personal_data(column.text)
    elif kind is LogicalType.DATETIME:
        times = column.datetimes.dropna()
        low, high = (times.min(), times.max()) if len(times) else (None, None)
        result.datetime = DatetimeStats(
            min=low.isoformat() if low is not None else None,
            max=high.isoformat() if high is not None else None,
            span_days=(high - low).total_seconds() / 86400 if low is not None and high is not None else None,
        )
    return result


def _observations(columns: list[ColumnProfile], profile: DatasetProfile) -> list[Observation]:
    found: list[Observation] = []

    def note(code: str, column: str | None, message: str) -> None:
        found.append(Observation(code=code, column=column, message=message))

    if profile.duplicate_rows:
        note(
            "duplicate_rows", None,
            f"{profile.duplicate_rows:,} rows ({profile.duplicate_fraction:.1%}) repeat an earlier row exactly.",
        )  # fmt: skip
    for c in columns:
        if c.missing_count == c.count:
            note("empty_column", c.name, f"'{c.name}' has no values at all.")
            continue
        if c.missing_fraction >= 0.05:
            note("missing_values", c.name, f"'{c.name}' is missing in {c.missing_fraction:.1%} of rows.")
        if c.invalid_count:
            note(
                "invalid_values",
                c.name,
                f"{c.invalid_count:,} value{'s' if c.invalid_count > 1 else ''} in '{c.name}' cannot be read as "
                f"{c.logical_type.value}.",
            )
        if c.is_constant:
            note("constant_column", c.name, f"'{c.name}' has a single value, so it carries no information.")
        if c.is_potential_identifier:
            repeats = c.count - c.missing_count - c.unique_count
            if repeats:
                note(
                    "repeated_identifier", c.name,
                    f"'{c.name}' looks like an identifier, but {repeats:,} rows repeat an earlier value.",
                )  # fmt: skip
            else:
                note("potential_identifier", c.name, f"'{c.name}' is different on every row and may be an identifier.")
        for p in c.placeholders:
            certainty = "is almost certainly a placeholder for a missing value" if p.certain else "may be a placeholder"
            note(
                "placeholder_values" if p.certain else "possible_placeholder", c.name,
                f"'{p.value}' appears {p.count:,} times in '{c.name}' and {certainty}. {p.reason}",
            )  # fmt: skip
        if c.personal_data:
            note(
                "personal_data", c.name,
                f"'{c.name}' seems to hold {c.personal_data}. Remove or mask them unless the model needs them.",
            )  # fmt: skip
        if c.formatted_as:
            note(
                "formatted_values", c.name,
                f"'{c.name}' holds {c.formatted_as}, so it is treated as text. Export plain numbers "
                "or ISO 8601 dates to have it checked as such.",
            )  # fmt: skip
        if c.numeric and c.numeric.infinite:
            note("infinite_values", c.name, f"'{c.name}' has {c.numeric.infinite:,} infinite values.")
        if c.numeric and c.numeric.outlier_count and c.count and c.numeric.shape != "discrete":
            note(
                "potential_outliers", c.name,
                f"{c.numeric.outlier_count:,} values in '{c.name}' lie outside the 1.5 × IQR fences. "
                "They may be legitimate.",
            )  # fmt: skip
        if c.categorical and c.categorical.inconsistent_count:
            note(
                "inconsistent_spelling", c.name,
                f"{c.categorical.inconsistent_count:,} values in '{c.name}' differ from a more common value "
                "only by case or spacing.",
            )  # fmt: skip
        if c.categorical and c.categorical.possible_typos:
            shown = ", ".join(f"'{rare}' for '{common}'" for rare, common in c.categorical.possible_typos[:3])
            note("possible_typos", c.name, f"'{c.name}' may contain typing errors: {shown}.")
    if profile.class_imbalance_ratio and profile.class_imbalance_ratio >= 10:
        note(
            "class_imbalance", profile.target_column,
            f"The most common class is {profile.class_imbalance_ratio:.1f} times as frequent as the rarest.",
        )  # fmt: skip
    for hint in profile.leakage:
        note("possible_leakage", hint.column, hint.message)
    strongest = profile.relationships.strongest if profile.relationships else []
    for pair in [p for p in strongest if abs(p.strength) >= 0.98][:5]:
        if pair.a_level is None and pair.b_level is None:
            note(
                "redundant_columns", pair.a,
                f"'{pair.a}' and '{pair.b}' carry nearly the same information (rank correlation {pair.strength:.3f}).",
            )  # fmt: skip
    unnamed = [c.name for c in columns if re.fullmatch(r"[+-]?[0-9]+([.,][0-9]+)?", c.name.strip())]
    if len(columns) >= 2 and len(unnamed) >= 0.5 * len(columns):
        note(
            "header_looks_like_data", None,
            f"{len(unnamed)} of {len(columns)} column names are numbers. The file may lack a header row.",
        )  # fmt: skip
    return found


def profile_table(table: Table, target_column: str | None = None) -> DatasetProfile:
    columns: list[ColumnProfile] = []
    any_missing = np.zeros(table.num_rows, dtype=bool)
    classes: list[CategoryCount] | None = None
    ratio: float | None = None
    for column in table.iter_columns():
        columns.append(profile_column(column))
        any_missing |= column.missing
        if column.name == target_column:
            counts = column.value_counts
            if 0 < len(counts) <= 100:
                total = int(counts.sum())
                classes = [
                    CategoryCount(value=str(clip_text(v)), count=int(c), fraction=int(c) / total)
                    for v, c in counts.items()
                ]
                ratio = float(counts.iloc[0] / counts.iloc[-1]) if len(counts) > 1 else None

    rows = table.num_rows
    distinct = len(np.unique(table.row_hashes()))
    missing = sum(c.missing_count for c in columns)
    types: dict[str, int] = defaultdict(int)
    for c in columns:
        types[c.logical_type.value] += 1
    profile = DatasetProfile(
        row_count=rows,
        column_count=len(columns),
        memory_bytes=sum(c.memory_bytes for c in columns),
        missing_cells=missing,
        missing_fraction=missing / (rows * len(columns)) if rows and columns else 0.0,
        rows_with_missing=int(any_missing.sum()),
        duplicate_rows=rows - distinct,
        duplicate_fraction=(rows - distinct) / rows if rows else 0.0,
        type_counts=dict(types),
        constant_columns=[c.name for c in columns if c.is_constant],
        potential_identifiers=[c.name for c in columns if c.is_potential_identifier],
        target_column=target_column if table.has(target_column or "") else None,
        class_distribution=classes,
        class_imbalance_ratio=ratio,
        columns=columns,
        observations=[],
        relationships=measure_relationships(table),
        leakage=find_leakage(table, target_column),
        version=PROFILE_VERSION,
    )
    profile.observations = _observations(columns, profile)
    return profile
