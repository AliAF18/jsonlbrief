# jsonlbrief

Profiles a JSONL dataset and prints a compact brief: field paths, types, missing values, nulls, unique counts, ranges, array lengths, top values, and bad lines. It also prints a Markdown table or JSON.

## Why

I inspect JSONL training and evaluation data often, and I kept writing the same throwaway scripts to answer basic questions: which fields are always present, where the nulls are, which fields changed type between records, and whether the file has broken lines. jsonlbrief answers those in one command. It reads the file line by line and has no dependencies.

## Install

Clone the repository and run it:

```powershell
git clone https://github.com/AliAF18/jsonlbrief.git
cd jsonlbrief
py jsonlbrief.py --help
```

Or install the command:

```powershell
py -m pip install .
jsonlbrief --help
```

On Linux and macOS, use `python3` instead of `py` if needed.

## Usage

```text
> jsonlbrief eval.jsonl
File: eval.jsonl
Records: 5
Bad lines: 1
Non-object lines: 1
Empty lines: 0
Fields: 8 (max depth 3)
First error: line 5: Expecting value: line 1 column 1 (char 0)

path         type     present  missing  null  unique  range / length                top values
-----------  -------  -------  -------  ----  ------  ----------------------------  ----------------------------------------
id           string   5        0        0     5       len 2..2                      e1 (1), e2 (1), e3 (1)
meta         object   5        0        1     -       keys 1..2                     -
meta.source  string   4        1        0     3       len 3..3                      web (2), api (1), cli (1)
meta.tokens  integer  3        2        0     3       64 .. 128 (mean 96)           128 (1), 96 (1), 64 (1)
ok           boolean  5        0        0     2       -                             true (4), false (1)
prompt       string   5        0        0     5       len 16..20                    Summarize the report (1), Translate t...
score        number   4        1        1     3       0.74 .. 0.91 (mean 0.843333)  0.91 (1), 0.74 (1), 0.88 (1)
tags         array    5        0        0     -       len 0..2                      -
```

Markdown output for a report or issue:

```powershell
jsonlbrief eval.jsonl --markdown
```

JSON output for another script:

```powershell
jsonlbrief eval.jsonl --json
```

Other useful flags:

```powershell
# Only top-level fields.
jsonlbrief eval.jsonl --max-depth 1

# Profile the first 10,000 records of a large file.
jsonlbrief huge.jsonl --max-records 10000

# Show five top values per field.
jsonlbrief eval.jsonl --top 5
```

| Flag | Meaning |
| --- | --- |
| `--max-records N` | Stop after N valid object records. |
| `--max-depth N` | Deepest nested object path to expand. Default: 3. |
| `--top N` | Number of top values per field. Default: 3. |
| `--encoding` | Text encoding. Default: `utf-8-sig`, which also handles a byte-order mark. |
| `--markdown` | Print a Markdown table. |
| `--json` | Print a JSON object. |

## How it reads a file

- Each line is one JSON object. Blank lines are skipped and counted.
- Invalid JSON does not stop the run. It is counted, and the first five errors are kept for JSON output.
- Objects are expanded up to `--max-depth`. The parent object is profiled too. Arrays are leaves.
- `Present` counts records that contain the path, including null values. `Missing` is the record count minus present. `Null` counts values that are present but null.
- Types are `integer`, `number`, `boolean`, `string`, `array`, `object`, or `null`. Mixed types show `+` (for example `string+`). JSON output carries the full type map.
- `Unique` counts distinct scalar values. Arrays and objects show `-`.
- `Range / length` shows numeric min/max/mean, string length, array length, or object key count.

## Limits

- Every line must be a JSON object. Arrays and scalars are counted as non-object lines.
- Arrays are not expanded element by element.
- Unique values and top values are kept in memory per path. Use `--max-records` for very large files.
- A literal key containing a dot and a nested path can look the same in the output.
- It does not repair invalid JSON, validate a training schema, or count tokens.
- It profiles one file at a time.

## Development

Run the tests with the standard library:

```powershell
py -m unittest discover -s tests -v
```

## License

MIT. See [LICENSE](LICENSE).
