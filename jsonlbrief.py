"""Profile a JSONL dataset and print a compact brief."""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple

VERSION = "0.1.0"


def type_name(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return type(value).__name__


def format_number(value: Optional[float]) -> Optional[str]:
    if value is None:
        return None
    if float(value).is_integer() and abs(value) < 1e15:
        return str(int(value))
    return f"{value:.6g}"


def scalar_token(value: Any) -> Optional[str]:
    kind = type_name(value)
    if kind == "boolean":
        return "true" if value else "false"
    if kind in ("integer", "number"):
        return format_number(float(value))
    if kind == "string":
        return value
    return None


def walk_record(value: Any, path: str, depth: int, max_depth: int) -> Iterator[Tuple[str, Any]]:
    yield (path, value)

    if isinstance(value, dict) and depth < max_depth:
        for key, child in value.items():
            child_path = f"{path}.{key}" if path else str(key)
            yield from walk_record(child, child_path, depth + 1, max_depth)


@dataclass
class FieldProfile:
    path: str
    present: int = 0
    nulls: int = 0
    types: Counter = field(default_factory=Counter)
    unique: set = field(default_factory=set)
    counts: Counter = field(default_factory=Counter)
    min_num: Optional[float] = None
    max_num: Optional[float] = None
    sum_num: float = 0.0
    num_count: int = 0
    length_min: Optional[int] = None
    length_max: Optional[int] = None
    array_len_min: Optional[int] = None
    array_len_max: Optional[int] = None
    array_len_sum: int = 0
    array_len_count: int = 0
    object_keys_min: Optional[int] = None
    object_keys_max: Optional[int] = None
    kind: str = "empty"
    mixed: bool = False
    missing: int = 0
    unique_count: Optional[int] = None
    top: List[Tuple[str, int]] = field(default_factory=list)

    def feed(self, value: Any) -> None:
        self.present += 1

        if value is None:
            self.nulls += 1
            return

        kind = type_name(value)
        self.types[kind] += 1

        if kind in ("integer", "number"):
            number = float(value)
            if math.isfinite(number):
                self.min_num = number if self.min_num is None else min(self.min_num, number)
                self.max_num = number if self.max_num is None else max(self.max_num, number)
                self.sum_num += number
                self.num_count += 1
            token = scalar_token(value)
            if token is not None:
                self.unique.add(token)
                self.counts[token] += 1
        elif kind == "string":
            length = len(value)
            self.length_min = length if self.length_min is None else min(self.length_min, length)
            self.length_max = length if self.length_max is None else max(self.length_max, length)
            self.unique.add(value)
            self.counts[value] += 1
        elif kind == "boolean":
            token = scalar_token(value)
            self.unique.add(token)
            self.counts[token] += 1
        elif kind == "array":
            length = len(value)
            self.array_len_min = length if self.array_len_min is None else min(self.array_len_min, length)
            self.array_len_max = length if self.array_len_max is None else max(self.array_len_max, length)
            self.array_len_sum += length
            self.array_len_count += 1
        elif kind == "object":
            length = len(value)
            self.object_keys_min = length if self.object_keys_min is None else min(self.object_keys_min, length)
            self.object_keys_max = length if self.object_keys_max is None else max(self.object_keys_max, length)

    def finish(self, records: int, top_n: int) -> None:
        self.missing = records - self.present
        self.top = self.counts.most_common(top_n)

        if not self.types:
            self.kind = "null" if self.nulls else "empty"
        else:
            self.kind = max(self.types, key=self.types.get)
            self.mixed = len(self.types) > 1

        if self.kind in ("array", "object"):
            self.unique_count = None
        else:
            self.unique_count = len(self.unique)

    def range_text(self) -> str:
        if self.kind in ("integer", "number") and self.min_num is not None:
            text = f"{format_number(self.min_num)} .. {format_number(self.max_num)}"
            if self.num_count:
                text += f" (mean {format_number(self.sum_num / self.num_count)})"
            return text
        if self.kind == "string" and self.length_min is not None:
            return f"len {self.length_min}..{self.length_max}"
        if self.kind == "array" and self.array_len_min is not None:
            return f"len {self.array_len_min}..{self.array_len_max}"
        if self.kind == "object" and self.object_keys_min is not None:
            return f"keys {self.object_keys_min}..{self.object_keys_max}"
        return "-"

    def type_text(self) -> str:
        return self.kind + ("+" if self.mixed else "")

    def top_text(self) -> str:
        if not self.top:
            return "-"
        return truncate(", ".join(f"{value} ({count})" for value, count in self.top))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "path": self.path,
            "type": self.kind,
            "mixed": self.mixed,
            "types": dict(self.types),
            "present": self.present,
            "missing": self.missing,
            "null": self.nulls,
            "unique": self.unique_count,
            "min": format_number(self.min_num),
            "max": format_number(self.max_num),
            "mean": self.sum_num / self.num_count if self.num_count else None,
            "length_min": self.length_min,
            "length_max": self.length_max,
            "array_length_min": self.array_len_min,
            "array_length_max": self.array_len_max,
            "object_keys_min": self.object_keys_min,
            "object_keys_max": self.object_keys_max,
            "top": [{"value": value, "count": count} for value, count in self.top],
        }


@dataclass
class Profile:
    path: str
    records: int
    fields: List[FieldProfile]
    max_depth: int
    bad_lines: int = 0
    non_object_lines: int = 0
    empty_lines: int = 0
    errors: List[Tuple[int, str]] = field(default_factory=list)
    limited: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "file": self.path,
            "records": self.records,
            "fields": [item.to_dict() for item in self.fields],
            "max_depth": self.max_depth,
            "bad_lines": self.bad_lines,
            "non_object_lines": self.non_object_lines,
            "empty_lines": self.empty_lines,
            "errors": [{"line": line, "message": message} for line, message in self.errors],
            "limited": self.limited,
            "summary": {
                "fields": len(self.fields),
                "bad_lines": self.bad_lines,
                "non_object_lines": self.non_object_lines,
                "empty_lines": self.empty_lines,
            },
        }


def truncate(value: str, width: int = 42) -> str:
    value = value.replace("\n", " ").replace("\r", " ")
    return value if len(value) <= width else value[: width - 3] + "..."


def profile_jsonl(
    path: str,
    max_records: Optional[int] = None,
    max_depth: int = 3,
    top_n: int = 3,
    encoding: str = "utf-8-sig",
) -> Profile:
    fields: Dict[str, FieldProfile] = {}
    records = 0
    bad_lines = 0
    non_object_lines = 0
    empty_lines = 0
    errors: List[Tuple[int, str]] = []

    with open(path, "r", encoding=encoding) as handle:
        for line_number, line in enumerate(handle, start=1):
            if max_records is not None and records >= max_records:
                break

            stripped = line.strip()

            if not stripped:
                empty_lines += 1
                continue

            try:
                value = json.loads(stripped)
            except json.JSONDecodeError as error:
                bad_lines += 1
                if len(errors) < 5:
                    errors.append((line_number, str(error)))
                continue

            if not isinstance(value, dict):
                non_object_lines += 1
                continue

            records += 1

            for key, child in value.items():
                for field_path, field_value in walk_record(child, str(key), 1, max_depth):
                    field_profile = fields.get(field_path)
                    if field_profile is None:
                        field_profile = FieldProfile(field_path)
                        fields[field_path] = field_profile
                    field_profile.feed(field_value)

    for field_profile in fields.values():
        field_profile.finish(records, top_n)

    return Profile(
        path=path,
        records=records,
        fields=sorted(fields.values(), key=lambda item: item.path),
        max_depth=max_depth,
        bad_lines=bad_lines,
        non_object_lines=non_object_lines,
        empty_lines=empty_lines,
        errors=errors,
        limited=max_records is not None,
    )


def human_report(profile: Profile) -> str:
    rows = [
        [
            item.path,
            item.type_text(),
            f"{item.present:,}",
            f"{item.missing:,}",
            f"{item.nulls:,}",
            "-" if item.unique_count is None else f"{item.unique_count:,}",
            item.range_text(),
            item.top_text(),
        ]
        for item in profile.fields
    ]
    headers = ["path", "type", "present", "missing", "null", "unique", "range / length", "top values"]
    widths = [
        min(
            40,
            max(
                len(headers[index]),
                max((len(row[index]) for row in rows), default=0),
            ),
        )
        for index in range(len(headers))
    ]

    def line(cells: Sequence[str]) -> str:
        return "  ".join(
            truncate(cell, widths[index]).ljust(widths[index])
            for index, cell in enumerate(cells)
        ).rstrip()

    output = [
        f"File: {profile.path}",
        f"Records: {profile.records:,}" + (" (limited)" if profile.limited else ""),
        f"Bad lines: {profile.bad_lines:,}",
        f"Non-object lines: {profile.non_object_lines:,}",
        f"Empty lines: {profile.empty_lines:,}",
        f"Fields: {len(profile.fields):,} (max depth {profile.max_depth})",
    ]

    if profile.errors:
        line_number, message = profile.errors[0]
        output.append(f"First error: line {line_number}: {truncate(message, 80)}")

    if not profile.fields:
        output.append("")
        output.append("No object records or fields found.")
        return "\n".join(output)

    output.append("")
    output.append(line(headers))
    output.append(line(["-" * width for width in widths]))
    output.extend(line(row) for row in rows)

    return "\n".join(output)


def markdown_report(profile: Profile) -> str:
    def cell(value: str) -> str:
        return value.replace("|", "\\|").replace("\n", " ")

    lines = [
        "| Path | Type | Present | Missing | Null | Unique | Range / length | Top values |",
        "| --- | --- | ---: | ---: | ---: | ---: | --- | --- |",
    ]

    for item in profile.fields:
        lines.append(
            "| "
            + " | ".join(
                cell(value)
                for value in (
                    item.path,
                    item.type_text(),
                    f"{item.present:,}",
                    f"{item.missing:,}",
                    f"{item.nulls:,}",
                    "-" if item.unique_count is None else f"{item.unique_count:,}",
                    item.range_text(),
                    item.top_text(),
                )
            )
            + " |"
        )

    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="jsonlbrief",
        description="Profile a JSONL dataset: field paths, types, missing values, nulls, ranges, and top values.",
    )
    parser.add_argument("path", help="JSONL file to profile")
    parser.add_argument("--max-records", type=int, default=None, help="stop after N object records")
    parser.add_argument(
        "--max-depth",
        type=int,
        default=3,
        help="deepest nested object path to expand (default: 3)",
    )
    parser.add_argument("--top", type=int, default=3, help="top values per field (default: 3)")
    parser.add_argument("--encoding", default="utf-8-sig", help="text encoding (default: utf-8-sig)")
    parser.add_argument("--json", action="store_true", help="print JSON")
    parser.add_argument("--markdown", action="store_true", help="print a Markdown table")
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    args = parser.parse_args(argv)

    if args.json and args.markdown:
        print("jsonlbrief: choose either --json or --markdown", file=sys.stderr)
        return 2
    if args.max_records is not None and args.max_records < 0:
        print("jsonlbrief: --max-records cannot be negative", file=sys.stderr)
        return 2
    if args.max_depth < 1:
        print("jsonlbrief: --max-depth must be at least 1", file=sys.stderr)
        return 2
    if args.top < 1:
        print("jsonlbrief: --top must be at least 1", file=sys.stderr)
        return 2

    try:
        profile = profile_jsonl(
            args.path,
            max_records=args.max_records,
            max_depth=args.max_depth,
            top_n=args.top,
            encoding=args.encoding,
        )
    except (OSError, UnicodeError, ValueError) as error:
        print(f"jsonlbrief: {error}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(profile.to_dict(), indent=2, ensure_ascii=False))
    elif args.markdown:
        print(markdown_report(profile))
    else:
        print(human_report(profile))

    return 0


if __name__ == "__main__":
    sys.exit(main())
