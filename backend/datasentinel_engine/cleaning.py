"""Write a pandas script that repairs what the profile found.

The server never changes uploaded data. The script is text for a person to read
and run on their own copy; the result can be uploaded as the next version. Only
repairs that lose nothing real are active. Everything that needs a decision is
listed at the end and switched off.

Column names and values come from the upload, so they enter the script only as
``repr`` literals and never as code or bare comments.
"""

from __future__ import annotations

from .ingestion.inference import NULL_TOKENS
from .profiling import ColumnProfile, DatasetProfile
from .types import LogicalType, Model


class CleaningStep(Model):
    title: str
    column: str | None = None
    #: Values or rows the step touches. None when it cannot be known beforehand.
    affected: int | None = None
    #: False: a suggestion that stays switched off until someone decides.
    active: bool = True


class CleaningPlan(Model):
    steps: list[CleaningStep]
    script: str


_HEAD = '''"""Repairs for {label}, written from its DataSentinel profile.

    python clean.py input.csv output.csv

Read it before you run it. It writes a new file and never touches the input.
"""

import re
import sys

import numpy as np
import pandas as pd

NULL_TOKENS = {tokens!r}


def read(path):
    if path.lower().endswith(".parquet"):
        return pd.read_parquet(path)
    # Everything as text first, so that codes such as 007 keep their zeros.
    return pd.read_csv(path, dtype=str, keep_default_na=False, na_values=NULL_TOKENS, sep={delimiter!r}, encoding={encoding!r})


def write(frame, path):
    if path.lower().endswith(".parquet"):
        frame.to_parquet(path, index=False)
    else:
        frame.to_csv(path, index=False)


def to_number(values, whole=False):
    """Text to numbers. What is not a number becomes missing."""
    numbers = pd.to_numeric(values, errors="coerce")
    return numbers.astype("Int64") if whole and numbers.dropna().mod(1).eq(0).all() else numbers


def unify_spelling(values):
    """Give 'North', ' north' and 'NORTH' the spelling that is most common."""
    key = values.map(lambda v: re.sub(r"\\s+", " ", v.strip()).casefold(), na_action="ignore")
    common = values.groupby(key).agg(lambda group: group.value_counts().index[0])
    return key.map(common)


def main(source, target):
    frame = read(source)
    rows = len(frame)
'''

_TAIL = """
    write(frame, target)
    print(f"{rows:,} rows read, {len(frame):,} written to {target}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("Usage: python clean.py INPUT OUTPUT")
    main(sys.argv[1], sys.argv[2])
"""


def _literal(column: ColumnProfile, value: str) -> object:
    if column.logical_type.is_numeric:
        number = float(value)
        return int(number) if number == round(number) else number
    return value


def cleaning_plan(
    profile: DatasetProfile,
    label: str = "this dataset",
    delimiter: str | None = ",",
    encoding: str | None = "utf-8-sig",
) -> CleaningPlan:
    steps: list[CleaningStep] = []
    body: list[str] = []
    later: list[str] = []

    def step(title: str, code: list[str], column: str | None = None, affected: int | None = None) -> None:
        steps.append(CleaningStep(title=title, column=column, affected=affected))
        body.extend(["", f"    # {title}", *(f"    {line}" for line in code)])

    def suggest(title: str, code: str, column: str | None = None, affected: int | None = None) -> None:
        steps.append(CleaningStep(title=title, column=column, affected=affected, active=False))
        later.extend([f"    # {title}", f"    # {code}"])

    numeric = [c for c in profile.columns if c.logical_type.is_numeric and c.missing_count < c.count]
    if numeric:
        whole = [c.name for c in numeric if c.logical_type is LogicalType.INTEGER]
        body += ["", "    # Numbers as numbers"]
        body += [f"    for name in {[c.name for c in numeric]!r}:"]
        body += [f"        frame[name] = to_number(frame[name], whole=name in {whole!r})"]
    unreadable = [c for c in numeric if c.invalid_count]
    for c in unreadable:
        # Done by to_number above; listed so that nobody is surprised.
        steps.append(
            CleaningStep(title="Turn unreadable numbers into missing values", column=c.name, affected=c.invalid_count)
        )
    if profile.duplicate_rows:
        step(
            "Keep the first of each set of identical rows",
            ["frame = frame.drop_duplicates(ignore_index=True)"],
            affected=profile.duplicate_rows,
        )
    for c in profile.columns:
        name = repr(c.name)
        certain = [p for p in c.placeholders if p.certain]
        if certain and c.logical_type is not LogicalType.DATETIME:
            values = [_literal(c, p.value) for p in certain]
            step(
                "Turn placeholders into missing values",
                [f"frame[{name}] = frame[{name}].mask(frame[{name}].isin({values!r}))"],
                c.name, c.hidden_missing,
            )  # fmt: skip
        if c.numeric and c.numeric.infinite:
            step(
                "Turn infinite values into missing values",
                [f"frame[{name}] = frame[{name}].replace([np.inf, -np.inf], np.nan)"],
                c.name, c.numeric.infinite,
            )  # fmt: skip
        if c.categorical and c.categorical.inconsistent_count:
            step(
                "Use one spelling for values that differ only by case or spacing",
                [f"frame[{name}] = unify_spelling(frame[{name}])"],
                c.name, c.categorical.inconsistent_count,
            )  # fmt: skip
        if c.formatted_as and "thousands" in c.formatted_as:
            step(
                "Remove thousands separators",
                [f'frame[{name}] = to_number(frame[{name}].str.replace(",", "", regex=False))'],
                c.name, c.count - c.missing_count,
            )  # fmt: skip
        if c.formatted_as and "percent" in c.formatted_as:
            step(
                "Turn percentages into fractions",
                [f'frame[{name}] = to_number(frame[{name}].str.rstrip("% ").str.replace(",", ".", regex=False)) / 100'],
                c.name, c.count - c.missing_count,
            )  # fmt: skip
        if c.categorical and c.categorical.possible_typos:
            fixes = {rare: common for rare, common in c.categorical.possible_typos}
            suggest(
                "Correct likely typing errors", f"frame[{name}] = frame[{name}].replace({fixes!r})", c.name, len(fixes)
            )
        for p in c.placeholders:
            if not p.certain and c.logical_type is not LogicalType.DATETIME:
                suggest(
                    "Turn a possible placeholder into a missing value",
                    f"frame[{name}] = frame[{name}].mask(frame[{name}].isin([{_literal(c, p.value)!r}]))",
                    c.name, p.count,
                )  # fmt: skip
        if c.is_constant or c.missing_count == c.count:
            why = "is always empty" if c.missing_count == c.count else "has a single value"
            suggest(f"Drop a column that {why}", f"frame = frame.drop(columns=[{name}])", c.name)
    for hint in profile.leakage:
        suggest(
            "Drop a column that gives the label away", f"frame = frame.drop(columns=[{hint.column!r}])", hint.column
        )
    if later:
        body += ["", "    # Your decision: remove the '# ' in front of a line to apply it.", *later]
    head = _HEAD.format(
        label=repr(label).replace('"""', "'''").replace("\\", "/"),
        tokens=NULL_TOKENS, delimiter=delimiter or ",",
        encoding="utf-8-sig" if encoding in (None, "utf-8") else encoding,  # Accepts a byte order mark, too.

    )  # fmt: skip
    return CleaningPlan(steps=steps, script=head + "\n".join(body) + "\n" + _TAIL)
