"""Read a prediction queue once per session. Positions are zero-based internally."""
import csv
import hashlib
from dataclasses import dataclass
from io import BytesIO, StringIO
from pathlib import Path

import duckdb
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq


class ImportProblem(ValueError):
    pass


@dataclass(frozen=True)
class Queue:
    key: str
    name: str
    fields: tuple[str, ...]
    rows: pd.DataFrame

    def __len__(self):
        return len(self.rows)

    def row(self, position: int) -> dict:
        # Index columns independently. A mixed numeric Series can round 64-bit IDs
        # to the floating-point type of match_probability.
        return {name: self.rows[name].iat[position] for name in self.rows.columns}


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
    if not fields:
        raise ImportProblem("Include at least one pair of columns such as surname_l and surname_r.")
    return fields


def _columns(header, fields):
    selected = {f"{field}_{side}" for field in fields for side in "lr"}
    selected.add("match_probability")
    return [col for col in header if col in selected]


def _csv(raw: bytes):
    reader = csv.reader(StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    header = next(reader, [])
    fields = paired_fields(header)

    columns = _columns(header, fields)
    positions = {name: i for i, name in enumerate(header)}
    indices = [positions[name] for name in columns]

    def records():
        for n, row in enumerate(reader, start=2):
            if not row:
                continue
            if len(row) != len(header):
                raise ImportProblem(f"CSV record {n} has {len(row)} cells. Expected {len(header)}.")
            yield [row[i] for i in indices]

    return fields, pd.DataFrame(records(), columns=columns, dtype=object)


def _parquet(raw: bytes):
    schema = pq.read_schema(BytesIO(raw))
    fields = paired_fields(schema.names)
    columns = _columns(schema.names, fields)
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
    return fields, table.to_pandas(types_mapper=pd.ArrowDtype)


def load_queue(name: str, raw: bytes) -> Queue:
    readers = {".csv": _csv, ".parquet": _parquet}
    reader = readers.get(Path(name).suffix.lower())
    if reader is None:
        raise ImportProblem("Choose a CSV or Parquet file.")
    try:
        fields, data = reader(raw)
    except ImportProblem:
        raise
    except (ValueError, csv.Error, duckdb.Error, OSError, TypeError, OverflowError) as exc:
        raise ImportProblem("Cannot read this file. Check for valid UTF-8 CSV or Parquet.") from exc
    if data.empty:
        raise ImportProblem("The file contains no candidate pairs.")
    return Queue(hashlib.sha256(raw).hexdigest(), name, fields, data)
