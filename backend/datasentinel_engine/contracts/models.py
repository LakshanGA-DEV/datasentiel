"""Contract definition: a list of typed rules. Data only, never code."""

from __future__ import annotations

import re
from typing import Annotated, Literal, Self

import pyarrow as pa
import pyarrow.compute as pc
from pydantic import Field, field_validator, model_validator

from ..types import LogicalType, Model, Severity
from .expression import parse_expression

MAX_RULES = 5_000


class _RuleBase(Model):
    id: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_.\-]+$")
    severity: Severity = Severity.HIGH
    description: str | None = Field(default=None, max_length=300)
    recommendation: str | None = Field(default=None, max_length=300)


class _ColumnRule(_RuleBase):
    column: str = Field(min_length=1, max_length=300)


class _ValueRule(_ColumnRule):
    #: Share of checked values allowed to break the rule.
    tolerance: float = Field(default=0.0, ge=0.0, le=1.0)


class RequiredColumn(_ColumnRule):
    type: Literal["required_column"] = "required_column"


class ColumnType(_ColumnRule):
    type: Literal["column_type"] = "column_type"
    expected: LogicalType


class NullLimit(_ColumnRule):
    type: Literal["null_limit"] = "null_limit"
    max_fraction: float = Field(ge=0.0, le=1.0)


class ValueRange(_ValueRule):
    type: Literal["value_range"] = "value_range"
    min: float | None = None
    max: float | None = None

    @model_validator(mode="after")
    def _bounds(self) -> Self:
        if self.min is None and self.max is None:
            raise ValueError("Set a minimum, a maximum or both.")
        if self.min is not None and self.max is not None and self.min > self.max:
            raise ValueError("The minimum is larger than the maximum.")
        return self


class AllowedValues(_ValueRule):
    type: Literal["allowed_values"] = "allowed_values"
    values: list[str] = Field(min_length=1, max_length=5_000)

    @field_validator("values", mode="before")
    @classmethod
    def _as_text(cls, value: object) -> object:
        if isinstance(value, list):
            return [str(v).lower() if isinstance(v, bool) else str(v) for v in value]
        return value


class Pattern(_ValueRule):
    type: Literal["pattern"] = "pattern"
    #: RE2 syntax: linear time, so a pattern cannot hang the server.
    regex: str = Field(min_length=1, max_length=500)

    @field_validator("regex")
    @classmethod
    def _compiles(cls, value: str) -> str:
        try:
            pc.match_substring_regex(pa.array([""]), value)
        except pa.ArrowInvalid as error:
            raise ValueError("This is not a valid RE2 regular expression.") from error
        return value


class Unique(_ColumnRule):
    type: Literal["unique"] = "unique"


class PrimaryKey(_RuleBase):
    type: Literal["primary_key"] = "primary_key"
    columns: list[str] = Field(min_length=1, max_length=20)


class RowCount(_RuleBase):
    type: Literal["row_count"] = "row_count"
    min: int | None = Field(default=None, ge=0)
    max: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _bounds(self) -> Self:
        if self.min is None and self.max is None:
            raise ValueError("Set a minimum, a maximum or both.")
        if self.min is not None and self.max is not None and self.min > self.max:
            raise ValueError("The minimum is larger than the maximum.")
        return self


class Freshness(_ColumnRule):
    type: Literal["freshness"] = "freshness"
    max_age_hours: float = Field(gt=0)


class NoExtraColumns(_RuleBase):
    type: Literal["no_extra_columns"] = "no_extra_columns"
    columns: list[str] = Field(min_length=1, max_length=5_000)


class Expression(_RuleBase):
    type: Literal["expression"] = "expression"
    expression: str = Field(min_length=1, max_length=500)
    tolerance: float = Field(default=0.0, ge=0.0, le=1.0)

    @field_validator("expression")
    @classmethod
    def _parses(cls, value: str) -> str:
        parse_expression(value)
        return value


class MatchesReference(_RuleBase):
    """Rows keep the values they had in the reference version, found again by their key."""

    type: Literal["matches_reference"] = "matches_reference"
    key: list[str] = Field(min_length=1, max_length=20)
    columns: list[str] = Field(min_length=1, max_length=1_000)
    #: Share of compared rows allowed to differ.
    tolerance: float = Field(default=0.0, ge=0.0, le=1.0)
    allow_new_rows: bool = True
    allow_missing_rows: bool = True

    @model_validator(mode="after")
    def _apart(self) -> Self:
        if both := set(self.key) & set(self.columns):
            raise ValueError(f"'{sorted(both)[0]}' cannot be both a key and a compared column.")
        return self


Rule = Annotated[
    RequiredColumn
    | ColumnType
    | NullLimit
    | ValueRange
    | AllowedValues
    | Pattern
    | Unique
    | PrimaryKey
    | RowCount
    | Freshness
    | NoExtraColumns
    | Expression
    | MatchesReference,
    Field(discriminator="type"),
]


class Contract(Model):
    rules: list[Rule] = Field(min_length=1, max_length=MAX_RULES)

    @model_validator(mode="after")
    def _unique_ids(self) -> Self:
        seen: set[str] = set()
        for rule in self.rules:
            if rule.id in seen:
                raise ValueError(f"Rule id '{rule.id}' is used more than once.")
            seen.add(rule.id)
        return self


def slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.\-]+", "_", text)[:60] or "column"
