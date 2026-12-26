"""Read a prediction queue once per session. Positions are zero-based internally."""
import csv
import hashlib
from dataclasses import dataclass, field
from io import BytesIO, TextIOWrapper
from pathlib import Path

import duckdb
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from .comparison import source_text

CLUSTER_COLUMNS = ("cluster_id", "cluster_id_l", "cluster_id_r")
SCORES = ("match_probability", "match_weight")


class ImportProblem(ValueError):
    pass


@dataclass(frozen=True)
class Queue:
    key: str
    name: str
    fields: tuple[str, ...]
    rows: pd.DataFrame
    identifiers: tuple[str, ...]
    member_file: bool = False
    id_labels: dict[str, str] = field(default_factory=dict)
    publication: int | None = None

    @property
    def cluster_columns(self) -> tuple[str, ...]:
        return tuple(c for c in CLUSTER_COLUMNS if c in self.rows)

    def __len__(self):
        return len(self.rows)

    def row(self, position: int) -> dict:
        # Index columns independently. A mixed numeric Series can round 64-bit IDs
        # to the floating-point type of match_probability.
        return {name: self.rows[name].iat[position] for name in self.rows.columns}


def gamma_columns(columns) -> tuple[str, ...]:
    """Find prediction metadata without reclassifying paired record fields."""
    return tuple(col for col in columns if col.startswith("gamma_")
                 and col[6:].removesuffix("_label") and not col.endswith(("_l", "_r")))


def paired_fields(columns: list[str]) -> tuple[str, ...]:
    if any(not name.strip() for name in columns):
        raise ImportProblem("Every column needs a header.")
    if len({name.casefold() for name in columns}) != len(columns):
        raise ImportProblem("Column names must be unique, including case variants.")

    names = set(columns)
    fields = tuple(dict.fromkeys(
        name[:-2] for name in columns
        if name.endswith(("_l", "_r")) and name[:-2].strip()
        and name[:-2] + "_l" in names and name[:-2] + "_r" in names
    ))
    return fields


@dataclass(frozen=True)
class PredictionSchema:
    header: tuple[str, ...]
    fields: tuple[str, ...]
    member_file: bool = False

    def options(self, side: str) -> tuple[str, ...]:
        if self.member_file:
            return tuple(f"{f}_{side}" for f in self.fields if f != "source_dataset")
        return tuple(col for col in self.header
                     if col.endswith("_" + side) and col[:-2].strip()
                     and col[:-2] not in ("source_dataset", "cluster_id"))

    @property
    def defaults(self) -> tuple[str, ...]:
        return tuple(f"{name}_{side}" for name in ("unique_id", "id") for side in "lr"
                     if f"{name}_{side}" in self.options(side))


def _csv_reader(raw):
    return csv.reader(TextIOWrapper(BytesIO(raw), encoding="utf-8-sig", newline=""), strict=True)


def inspect_file(name: str, raw: bytes) -> PredictionSchema:
    """Determine the input layout and identifiers without reading the entire table."""
    try:
        suffix = Path(name).suffix.lower()
        if suffix == ".csv":
            header = next(_csv_reader(raw), [])
        elif suffix == ".parquet":
            header = pq.read_schema(BytesIO(raw)).names
        else:
            raise ImportProblem("Choose a CSV or Parquet file.")
    except (csv.Error, UnicodeError, pa.ArrowException, OSError) as exc:
        raise ImportProblem("Cannot read the header. Check for valid UTF-8 CSV or Parquet.") from exc
    paired = paired_fields(header)
    if not paired and "cluster_id" in header:
        fields = tuple(c for c in header if c not in (*CLUSTER_COLUMNS, *SCORES))
        if not set(fields) - {"source_dataset"}:
            raise ImportProblem("Include record fields as well as cluster_id.")
        return PredictionSchema(tuple(header), fields, member_file=True)
    fields = tuple(f for f in paired if f != "cluster_id")
    if not fields:
        raise ImportProblem("Include paired fields like surname_l and surname_r, "
                            "or a cluster_id column and one row per member.")
    return PredictionSchema(tuple(header), fields)


def _csv(raw: bytes, columns):
    reader = _csv_reader(raw)
    header = next(reader)
    positions = {name: i for i, name in enumerate(header)}
    indices = [positions[name] for name in columns]

    def records():
        for n, row in enumerate(reader, start=2):
            if not row:
                continue
            if len(row) != len(header):
                raise ImportProblem(f"CSV record {n} has {len(row)} cells. Expected {len(header)}.")
            yield [row[i] for i in indices]

    return pd.DataFrame(records(), columns=columns, dtype=object)


def _parquet(raw: bytes, columns):
    schema = pq.read_schema(BytesIO(raw))
    # Arrow retains timezone metadata and nanosecond precision on zoned timestamps.
    types = [schema.field(name).type for name in columns]
    if any(pa.types.is_timestamp(t) and t.tz for t in types):
        table = pq.ParquetFile(BytesIO(raw)).read(columns=columns)
    else:
        # Project only review columns, preserving file order and duplicate pairs.
        with duckdb.connect(config={"threads": 1}) as db:
            relation = db.read_parquet(BytesIO(raw)).set_alias('pairs')
            refs = [duckdb.ColumnExpression("pairs", c) for c in columns]
            table = relation.select(*refs).to_arrow_table()
    return table.to_pandas(types_mapper=pd.ArrowDtype)


def _member_pairs(data: pd.DataFrame, fields: tuple[str, ...]) -> pd.DataFrame:
    """One anchor per nonempty cluster. Keep remaining members in original file order."""
    anchors, left, right = {}, [], []
    for position, value in enumerate(data["cluster_id"]):
        label = source_text(value)
        if label is None or not label.strip():
            continue
        anchor = anchors.setdefault(label, position)
        if anchor != position:
            left.append(anchor)
            right.append(position)
    if not right:
        raise ImportProblem("No cluster has two or more records with a nonblank cluster ID.")
    records = data.loc[:, list(fields)]
    # Selecting each column independently avoids casting large integer keys to floats.
    return pd.concat([
        data["cluster_id"].iloc[right].reset_index(drop=True),
        records.iloc[left].reset_index(drop=True).add_suffix("_l"),
        records.iloc[right].reset_index(drop=True).add_suffix("_r"),
    ], axis=1)


def load_queue(name: str, raw: bytes, identifiers: tuple[str, ...] | None = None) -> Queue:
    schema = inspect_file(name, raw)
    if identifiers is None:
        identifiers = schema.defaults
    if set(identifiers).difference(schema.options("l"), schema.options("r")):
        raise ImportProblem("Select identifier columns present in this prediction file.")
    sources = ("source_dataset_l", "source_dataset_r") if "source_dataset" in schema.fields else ()
    export_ids = tuple(dict.fromkeys((*sources, *identifiers)))
    selected = {f"{field}_{side}" for field in schema.fields for side in "lr"}
    selected.update(export_ids)
    selected.update((*SCORES, *CLUSTER_COLUMNS, *gamma_columns(schema.header)))
    if schema.member_file:
        selected = {*schema.fields, "cluster_id"}
    columns = [col for col in schema.header if col in selected]
    reader = _csv if Path(name).suffix.lower() == ".csv" else _parquet
    try:
        data = reader(raw, columns)
        if schema.member_file:
            data = _member_pairs(data, schema.fields)
    except ImportProblem:
        raise
    except (ValueError, csv.Error, duckdb.Error, OSError, TypeError, OverflowError) as exc:
        raise ImportProblem("Cannot read this file. Check for valid UTF-8 CSV or Parquet.") from exc
    if data.empty:
        raise ImportProblem("The file contains no candidate pairs.")
    return Queue(hashlib.sha256(raw).hexdigest(), name, schema.fields, data, export_ids,
                 schema.member_file)
