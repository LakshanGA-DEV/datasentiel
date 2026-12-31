"""Labels that the rest of the data speaks against.

A rule finds labels that are impossible. This looks for labels that are possible
but probably wrong: models learn from the other rows what a row like this is
usually called, and a label is suspect when they firmly expect another one.

How far such an opinion can be trusted depends on the dataset. Where the columns
hardly say anything about the label, every surprise is just that. So the check
first tests itself: it swaps some labels between rows and looks how many of its
surprises are these. A good result makes the suspects reliable, a middling one
makes them hints, and after a bad one the check names nobody. The few numbers
that turn surprise into a probability were fitted on 17 public datasets and
measured on others; see docs/LABEL_CHECK.md.

It finds labels that are wrong here and there. A mistake that runs through the
whole dataset looks like the truth to anything that learns from it. Those need a
rule or a version to compare with.
"""

from __future__ import annotations

from typing import Literal

import numpy as np
from scipy import sparse
from sklearn.decomposition import TruncatedSVD
from sklearn.ensemble import ExtraTreesClassifier, RandomForestClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold

from .ingestion.inference import infer_type
from .ingestion.table import ColumnData, Table
from .leakage import _codes
from .relationships import eligible
from .types import LogicalType, Model, clip_text

Reliability = Literal["reliable", "hint", "none"]
LABEL_CHECK_VERSION = 1
MIN_ROWS = 100
MIN_PER_CLASS = 10
MAX_CLASSES = 200
MAX_COLUMNS = 200
MAX_TEXT_COLUMNS = 3
#: Models learn from at most this many rows. The remaining rows are judged by the same models.
MAX_ROWS = 10_000
FOLDS = 5
#: Share of labels that the self-test swaps.
PLANTED = 0.05
#: Planted errors that the self-test must notice. Fewer say nothing, whatever their share.
MIN_FOUND = 3
#: Suspects that a result names. The count is always complete.
MAX_LISTED = 5_000
#: Fitted. The last two correct for labels that are rare or common in this dataset.
_BIAS = -4.987
_WEIGHTS = {
    "given": -0.881,
    "best": 0.783,
    "precision": -2.208,
    "agreement": 3.446,
    "given_size": 0.512,
    "best_size": -0.618,
}
#: From this precision of the self-test on: slope and offset that make the probability true at that level.
_LEVELS: tuple[tuple[float, Reliability, float, float], ...] = (
    (0.4, "reliable", 1.56, 1.043),
    (0.2, "hint", 0.96, -0.145),
)


class SuspectLabel(Model):
    #: 1 is the first data row.
    row: int
    given: str
    suggested: str
    #: Estimated chance that the given label is wrong.
    probability: float


class SelfTest(Model):
    """What happened to wrong labels that the check planted itself, in a copy."""

    planted: int
    #: Share of the planted labels that surprised the models.
    found: float
    #: Share of all surprises that were planted. Real errors lower it too.
    precision: float


class LabelCheck(Model):
    version: int = LABEL_CHECK_VERSION
    column: str
    status: Literal["checked", "not_checked"]
    #: Why nothing was checked, in a sentence.
    reason: str = ""
    checked: int = 0
    #: Rows without a label, or with one too rare to learn.
    skipped: int = 0
    classes: int = 0
    features: list[str] = []
    #: How often the models, on rows they have not seen, expect the label that is there.
    agreement: float | None = None
    #: The same for always guessing the most common label.
    baseline: float | None = None
    self_test: SelfTest | None = None
    #: reliable: most suspects are wrong. hint: about half are. none: this data cannot tell, so nobody is named.
    reliability: Reliability = "none"
    threshold: float = 0.5
    suspects: int = 0
    listed: list[SuspectLabel] = []

    @property
    def share(self) -> float:
        return self.suspects / self.checked if self.checked else 0.0


def _is_text(column: ColumnData) -> bool:
    if column.logical_type is not LogicalType.STRING or column.schema.all_missing or eligible(column):
        return False
    sample = [str(v) for v in column.text.drop_null().slice(0, 200).to_pylist()]
    return bool(sample) and float(np.mean([len(v.split()) for v in sample])) >= 3


class _Features:
    """Numbers for the trees, and words for a linear model when there is text."""

    def __init__(self, table: Table, target: str) -> None:
        dense: list[np.ndarray] = []
        words: list[sparse.csr_matrix] = []
        self.names: list[str] = []
        everything = np.arange(table.num_rows)
        for name in [c for c in table.column_names if c != target][:MAX_COLUMNS]:
            column = table.load(name)
            if column.logical_type is LogicalType.DATETIME:
                continue  # A label tied to the date is a trend, not a property of the row.
            if eligible(column):
                codes = _codes(column, everything)
                if np.ptp(codes) == 0:
                    continue
                dense.append(np.clip(codes, -1e30, 1e30).reshape(-1, 1))
            elif len(words) < MAX_TEXT_COLUMNS and _is_text(column):
                made = _words(column)
                if made is None:
                    continue
                words.append(made)
                size = min(100, made.shape[1] - 1)
                dense.append(TruncatedSVD(size, random_state=0).fit_transform(made))
            else:
                continue
            self.names.append(name)
        self.dense = np.hstack(dense) if dense else np.empty((table.num_rows, 0))
        self.words = sparse.hstack(words).tocsr() if words else None


def _words(column: ColumnData) -> sparse.csr_matrix | None:
    texts = column.text.fill_null("").to_pylist()
    try:
        made = TfidfVectorizer(sublinear_tf=True, ngram_range=(1, 2), min_df=2, max_features=50_000).fit_transform(
            texts
        )
    except ValueError:  # no word occurs twice
        return None
    return made if made.shape[1] > 2 else None


def _expect(features: _Features, rows: np.ndarray, labels: np.ndarray, others: np.ndarray, classes: int) -> np.ndarray:
    """Probability of each label. ``rows`` are judged by models that did not see them, ``others`` by all of them."""
    result = np.zeros((len(rows) + len(others), classes))
    for learn, judge in StratifiedKFold(FOLDS, shuffle=True, random_state=0).split(rows, labels):
        ask = np.concatenate([rows[judge], others])
        votes = np.zeros((len(ask), classes))
        for forest in (
            ExtraTreesClassifier(200, min_samples_leaf=2, random_state=0, n_jobs=-1),
            RandomForestClassifier(200, min_samples_leaf=3, random_state=0, n_jobs=-1),
        ):
            forest.fit(features.dense[rows[learn]], labels[learn])
            votes[:, forest.classes_] += forest.predict_proba(features.dense[ask]) / 2
        if features.words is not None:
            linear = LogisticRegression(alpha=0.2, max_iter=300).fit(features.words[rows[learn]], labels[learn])
            votes /= 2
            votes[:, linear.classes_] += linear.predict_proba(features.words[ask]) / 2
        result[judge] = votes[: len(judge)]
        result[len(rows) :] += votes[len(judge) :] / FOLDS
    return result


def _read(expected: np.ndarray, labels: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Chance of the given label, chance of the best other one, and which one that is."""
    place = np.arange(len(labels))
    given = expected[place, labels]
    rest = expected.copy()
    rest[place, labels] = -1
    return given, rest.max(axis=1), rest.argmax(axis=1)


def _logit(p: np.ndarray) -> np.ndarray:
    result: np.ndarray = np.log((p + 0.01) / (1.01 - p))
    return result


def _swap(labels: np.ndarray, count: int, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    """Exchange labels between pairs of rows, so that every label stays as common as it was."""
    changed, hit = labels.copy(), np.zeros(len(labels), dtype=bool)
    queue = rng.permutation(len(labels)).tolist()
    while hit.sum() < count and len(queue) > 1:
        a = queue.pop()
        place = next((i for i in range(len(queue) - 1, -1, -1) if labels[queue[i]] != labels[a]), None)
        if place is None:
            break
        b = queue.pop(place)
        changed[a], changed[b] = labels[b], labels[a]
        hit[[a, b]] = True
    return changed, hit


def check_labels(table: Table, target_column: str | None) -> LabelCheck | None:
    """None without a label column. ``not_checked`` with a reason when the data cannot answer."""
    if not target_column or not table.has(target_column):
        return None

    def cannot(reason: str) -> LabelCheck:
        return LabelCheck(column=target_column, status="not_checked", reason=reason)

    target = table.load(target_column)
    if target.logical_type in (LogicalType.DATETIME, LogicalType.UNSUPPORTED) or target.schema.all_missing:
        return cannot("The label holds dates, nested values or nothing at all.")
    counts = target.value_counts
    common = [v for v in counts.index if counts[v] >= MIN_PER_CLASS]
    if len(common) < 2:
        return cannot(f"Fewer than two labels occur at least {MIN_PER_CLASS} times, so there is no pattern to learn.")
    # A label that was kept as text may still be a measurement.
    kind = infer_type(target.text)[0] if target.logical_type is LogicalType.STRING else target.logical_type
    if len(common) > MAX_CLASSES or (kind is LogicalType.FLOAT and len(counts) > 20):
        return cannot("The label is a measurement or has too many different values. The check is for categories.")
    order = {value: i for i, value in enumerate(common)}
    codes = np.array([order.get(v, -1) for v in target.text.fill_null("").to_pylist()])
    codes[target.missing] = -1
    known = np.flatnonzero(codes >= 0)
    if len(known) < MIN_ROWS:
        return cannot(f"Only {len(known):,} rows have a usable label; the check needs {MIN_ROWS}.")
    features = _Features(table, target_column)
    if not features.names:
        return cannot("No other column says anything that could be learned from.")

    rng = np.random.default_rng(0)
    rows, others = known, known[:0]
    if len(known) > MAX_ROWS:
        chosen = rng.permutation(len(known))
        rows, others = np.sort(known[chosen[:MAX_ROWS]]), np.sort(known[chosen[MAX_ROWS:]])
        sizes = np.bincount(codes[rows], minlength=len(common))
        if sizes.min() < FOLDS:  # a rare label fell out of the sample
            keep = sizes[codes[known]] >= FOLDS
            known = known[keep]
            rows, others = rows[sizes[codes[rows]] >= FOLDS], others[sizes[codes[others]] >= FOLDS]
    # Numbered again without gaps, so that every class has rows.
    present, labels = np.unique(codes[rows], return_inverse=True)
    names = [common[i] for i in present]
    rest = np.searchsorted(present, codes[others])
    classes = len(names)
    if classes < 2:
        return cannot("Only one label is common enough to learn.")

    everyone, all_labels = np.concatenate([rows, others]), np.concatenate([labels, rest])
    given, best, suggestion = _read(_expect(features, rows, labels, others, classes), all_labels)
    agreement = float((given[: len(rows)] >= best[: len(rows)]).mean())
    baseline = float(np.bincount(labels).max() / len(labels))

    # The self-test: the same again with labels that are known to be wrong.
    changed, hit = _swap(labels, max(2, round(PLANTED * len(rows))), rng)
    test_given, test_best, _ = _read(_expect(features, rows, changed, rows[:0], classes), changed)
    surprised = test_best - test_given >= 0.5
    found = float((surprised & hit).sum() / hit.sum())
    precision = float((surprised & hit).sum() / surprised.sum()) if surprised.any() else 0.0

    size = np.log(np.bincount(labels, minlength=classes) / len(labels) + 0.005)
    factors = {
        "given": _logit(given),
        "best": _logit(best),
        "precision": precision,
        "agreement": agreement,
        "given_size": size[all_labels],
        "best_size": size[suggestion],
    }
    evidence = np.full(len(everyone), _BIAS)
    for factor, weight in _WEIGHTS.items():
        evidence += weight * factors[factor]
    reliability: Reliability = "none"
    wrong = np.zeros(len(evidence))
    for least, name, slope, offset in _LEVELS:
        if precision >= least and (surprised & hit).sum() >= MIN_FOUND:
            reliability, wrong = name, 1 / (1 + np.exp(-(slope * evidence + offset)))
            break
    suspect = np.flatnonzero((wrong >= 0.5) & (best > given))
    ranked = suspect[np.lexsort((everyone[suspect], -wrong[suspect]))]
    return LabelCheck(
        column=target_column,
        status="checked",
        reason=(
            ""
            if reliability != "none"
            else f"The other columns say too little about the label. The check swapped {int(hit.sum()):,} labels itself; "
            f"of {int(surprised.sum()):,} rows that then looked wrong, {int((surprised & hit).sum()):,} were these. "
            "So it names nobody."
        ),
        reliability=reliability,
        checked=len(everyone),
        skipped=table.num_rows - len(everyone),
        classes=classes,
        features=features.names,
        agreement=round(agreement, 4),
        baseline=round(baseline, 4),
        self_test=SelfTest(planted=int(hit.sum()), found=round(found, 4), precision=round(precision, 4)),
        suspects=len(ranked),
        listed=[
            SuspectLabel(
                row=int(everyone[i]) + 1,
                given=str(clip_text(names[all_labels[i]])),
                suggested=str(clip_text(names[suggestion[i]])),
                probability=round(float(wrong[i]), 3),
            )
            for i in ranked[:MAX_LISTED]
        ],
    )
