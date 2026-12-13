"""Per-session lookup of explicit alias groups from a local or linked CSV."""
import csv
from contextlib import contextmanager
from http.client import HTTPException
from io import TextIOWrapper
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import url2pathname, urlopen


class AliasIndex:
    """Index membership, keeping groups separate when an alias is ambiguous."""

    def __init__(self):
        """Map each spelling to the groups that explicitly list it."""
        self.groups: dict[str, set[str]] = {}

    def add(self, group: str, value: str):
        """Record a spelling without merging groups that share the same alias."""
        self.groups.setdefault(value.casefold(), set()).add(group)

    def directly_linked(self, left: str, right: str) -> bool:
        """Check a CSV canonical/variant pair without linking two sibling variants."""
        a, b = left.casefold(), right.casefold()
        return a != b and (a in self.groups.get(b, ()) or b in self.groups.get(a, ()))

    def matches(self, left: str, right: str) -> bool:
        """Check whether two distinct spellings belong to a common group."""
        a, b = left.casefold(), right.casefold()
        return a != b and a in self.groups and not self.groups[a].isdisjoint(self.groups.get(b, ()))


@contextmanager
def _open_csv(link: str, directory: Path):
    """Open a UTF-8 alias list from HTTPS, a local file URL or a filesystem path."""
    # Links come only from the server's fields.toml, never from an uploaded pair.
    if link.lower().startswith("https://"):
        with urlopen(link, timeout=10) as response:
            with TextIOWrapper(response, encoding="utf-8-sig", newline="") as stream:
                yield stream
        return

    if link.lower().startswith("file:"):
        uri = urlsplit(link)
        if uri.netloc not in ("", "localhost"):
            raise ValueError("use a local file URL or an HTTPS link")
        link = url2pathname(uri.path)
    elif "://" in link:
        raise ValueError("expected a local path, file URL or HTTPS link")
    path = directory / Path(link).expanduser()
    with path.open(encoding="utf-8-sig", newline="") as stream:
        yield stream


def load_aliases(link: str, directory: Path) -> AliasIndex:
    """Validate CSV headings and rows and index each group by its canonical name."""
    index = AliasIndex()
    try:
        with _open_csv(link, directory) as stream:
            reader = csv.reader(stream, strict=True)
            header = [col.strip().casefold() for col in next(reader, [])]
            if sorted(header) != ["alias", "canonical"]:
                raise ValueError("expected a CSV header with canonical and alias columns")
            canonical_col = header.index("canonical")
            for row in reader:
                if not row:
                    continue
                if len(row) != 2 or not all(value.strip() for value in row):
                    raise ValueError(f"expected two nonempty values on line {reader.line_num}")
                canonical = row[canonical_col].casefold()
                index.add(canonical, canonical)
                index.add(canonical, row[1 - canonical_col])
    except (OSError, HTTPException, UnicodeError, csv.Error, RuntimeError) as exc:
        # Do not include link credentials, query strings or source data in UI errors.
        raise ValueError("cannot read alias file. Check the path, link and UTF-8 CSV encoding") from exc
    if not index.groups:
        raise ValueError("alias file contains no entries")
    return index
