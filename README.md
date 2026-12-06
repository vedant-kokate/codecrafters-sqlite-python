[![progress-banner](https://backend.codecrafters.io/progress/sqlite/a4c73ed4-7aa4-44bd-9a0b-c117c8eeaaf7)](https://app.codecrafters.io/users/vedant-kokate?r=2qF)

# SQLite reader in Python

A program that reads SQLite database files directly, in about 300 lines of Python with no `sqlite3` module. It opens the `.db` file as raw bytes and follows SQLite's [file format](https://www.sqlite.org/fileformat.html): page headers, B-tree pages, variable-length integers and record headers. That is enough to answer simple `SELECT` queries. When the database has an index on the filtered column, it uses the index instead of reading the whole table.

It was built for the CodeCrafters [Build Your Own SQLite](https://codecrafters.io/challenges/sqlite) challenge.

```console
$ ./your_program.sh sample.db .dbinfo
database page size: 4096
number of tables: 3

$ ./your_program.sh sample.db .tables
apples oranges

$ ./your_program.sh sample.db "SELECT name, color FROM apples WHERE color = 'Yellow'"
Golden Delicious|Yellow

$ ./your_program.sh sample.db "SELECT COUNT(*) FROM oranges"
6
```

(`.dbinfo` reports 3 tables, not 2, because it counts every row in the schema table, and SQLite's internal `sqlite_sequence` table has a row there too. `.tables` hides names that start with `sqlite_`.)

## What it supports

- `.dbinfo`: the page size, read from byte 16 of the file header, and the number of schema entries
- `.tables`: the names of the user's tables
- `SELECT COUNT(*) FROM t`
- `SELECT a, b FROM t`
- `SELECT a, b FROM t WHERE col = 'value'`

## How a query runs

**1. Find the table.** Page 1 holds `sqlite_schema`. Each row in it has a type, a name, the table name, the root page number and the `CREATE` statement. The program finds the row for the table in the query. It works out the column order by splitting the `CREATE TABLE` text on commas.

A column declared `INTEGER PRIMARY KEY` gets special handling. SQLite stores that value as the row's *rowid* and leaves `NULL` in the record, so the program reads those columns from the rowid.

**2. Scan the table.** Without a usable index, it walks the table's B-tree. Interior pages (type `0x05`) contain only child page numbers plus a right-most pointer. Leaf pages (type `0x0D`) contain the rows. Each row starts with a varint for the payload size and a varint for the rowid. Then comes a record header listing one *serial type* per column, and the serial type gives each value's length (`(n-13)/2` bytes for text, and so on).

`COUNT(*)` adds up the cell count in each leaf page's header and never reads the rows themselves.

**3. Or use an index.** If the schema has an index named `idx_<table>_<column>` for the `WHERE` column, the program uses it in two steps:

- **Search the index B-tree** (interior `0x02`, leaf `0x0A`). Index keys are sorted, so on each interior page it finds the run of keys equal to the value. It then visits only the children around that run, instead of every child.
- **Look up each matching rowid** in the table B-tree. At each interior page it follows the first child whose key is greater than or equal to the rowid. That reads only a few pages per row, instead of scanning the whole table.

**Varints.** SQLite's variable-length integers hold 7 bits per byte for up to 8 bytes. The 9th byte, if present, holds a full 8 bits. `read_varint` handles both cases.

## Limitations

- Values are decoded as UTF-8 text. Rowid columns print correctly, but integer and float columns stored in the record don't.
- `WHERE` supports only one equality condition: `col = 'value'`.
- `COUNT(*)` with a `WHERE` but no matching index ignores the `WHERE` and counts every row.
- An index is found only by its `idx_<table>_<column>` name, and keys are compared as text.
- No overflow pages, so a row too big to fit in its page is read incorrectly.
- Splitting the `CREATE TABLE` text on commas breaks on types like `DECIMAL(10,2)`.
- The query is parsed by splitting it on whitespace. There is no real SQL parser.

## Running it

Requires [uv](https://docs.astral.sh/uv/) and Python 3.14 or newer. `sample.db` is in the repo. To try the index path on bigger databases, `download_sample_databases.sh` fetches `superheroes.db` (~1 MB) and `companies.db` (~7 MB):

```sh
./download_sample_databases.sh
./your_program.sh companies.db "SELECT id, name FROM companies WHERE country = 'eritrea'"
# 5729848|zara mining share company
# 6634629|asmara rental
# 121311|unilink s.c.
# 2102438|orange asmara it solutions
```

These are the same four rows `sqlite3` returns. The query takes about 50 ms on a 7 MB file because it goes through `idx_companies_country`. The rows come out in the order the index search reaches them, not sorted by rowid.
