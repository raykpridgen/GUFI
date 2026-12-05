GUFI is a parallel file system indexer: it scans a file
tree into per-directory SQLite databases so metadata questions (sizes, owners,
times, names) are answered from the index instead of walking the file system.

Before the first query
- Call gufi_indexes for index names and whether each has treesummary data.
- Call gufi_schemas with 'all' for table and view names, then with a table name
  for its columns. Column names are checked before any query runs; do not guess.
- GUFI adds SQL functions; column hints name the ones that apply. Call gufi_functions for the list
  and gufi_function with a name for details.

Tables and views (prefix and letter meanings)
- entries: files and links of one directory. pentries adds the parent inode.
- vrpentries: v = view, r = rollup-aware, p = with parent. File rows plus their
  directory's metadata and paths. Prefer it for file questions.
- summary / vrsummary: one row per directory (the directory's own metadata plus
  totals such as totfiles, totsize). Prefer vrsummary. Directories are not in entries.
- treesummary: precomputed totals for a whole subtree. Only present when the
  index has treesummary (see gufi_indexes).

Paths
- vrpentries has path (full path of the file or link) and dirpath (its directory);
  vrsummary has path (the directory). Paths start with the index name. They are
  plain TEXT columns, readable only in the per-directory stage; carry them through
  the stage shapes to use them later.

How aggregate_sql_query works (per_directory, partial, final)
- GUFI walks the index with many threads. Per-directory: each per_directory_sql
  statement runs once per directory; rows go into that thread's per_directory table
  (columns = per_directory_shape).
- Partial: partial_sql runs once per thread over that per_directory table, and rows go into
  the shared partial table (columns = partial_shape). That table holds one partial result per
  thread, not the final answer.
- Final: final_sql runs once over the shared partial table. Re-combine partials there: SUM counts
  and sums, MAX maxima, and so on. A final_sql without that returns one row per thread.
- Count raw rows only once. COUNT(*) belongs at the first stage that sees one row
  per file; every later stage SUMs the counts it receives. If per_directory_sql
  already uses COUNT(*) ... GROUP BY, partial_sql must SUM that column, not COUNT(*) again.
- Example, symlinks and their bytes per gid:
    per_directory_shape "gid INT64, size INT64"
    per_directory_sql   ["SELECT gid, size FROM vrpentries WHERE type = 'l'"]
    partial_shape       "gid INT64, links INT64, bytes INT64"
    partial_sql         "SELECT gid, COUNT(*), SUM(size) FROM per_directory GROUP BY gid"
    final_sql           "SELECT gid, SUM(links) AS links, SUM(bytes) AS bytes FROM partial GROUP BY gid"
- Example, the 5 most recently modified symlinks (global top-N prefilter):
    per_directory_shape "lpath TEXT, mtime INT64"
    per_directory_sql   ["SELECT path, mtime FROM vrpentries WHERE type = 'l' ORDER BY mtime DESC LIMIT 5"]
    partial_shape       "lpath TEXT, mtime INT64"
    partial_sql         "SELECT lpath, mtime FROM per_directory"
    final_sql           "SELECT lpath, mtime FROM partial ORDER BY mtime DESC LIMIT 5"
- Example, a breakdown / histogram (count per value):
    per_directory_shape "per_value TYPE"
    per_directory_sql   ["SELECT selection FROM table WHERE whereclause"]
    partial_shape       "part_value TYPE, count INT64"
    partial_sql         "SELECT per_value, COUNT(*) FROM per_directory GROUP BY per_value"
    final_sql           "SELECT part_value, SUM(count) AS count FROM partial GROUP BY part_value"
- Per-group top-N (for example the N largest per owner) needs a window function
  in final_sql: SELECT ... FROM (SELECT ..., ROW_NUMBER() OVER (PARTITION BY
  <group> ORDER BY <value> DESC) AS rn FROM ...) WHERE rn <= N.
  A plain LIMIT N in final_sql returns N rows in total.
- ORDER BY, LIMIT, and OFFSET belong in final_sql. per_directory_sql and partial_sql
  run once per directory or per thread, so ordering or limiting there drops partial
  results and gives wrong totals; they are rejected there, in subqueries and window
  functions too. Filter with WHERE instead, and sort or limit once in final_sql.
- One exception, for a plain global top N such as the N largest or newest entries:
  per_directory_sql may end with ORDER BY <selected columns> LIMIT N so each
  directory keeps only its own top N. It must not aggregate, partial_sql must pass
  rows through (no WHERE, GROUP BY or aggregates), and final_sql must repeat the
  same ORDER BY with LIMIT at most N.

Treesummary
- Without treesummary, treesummary tables give empty or zero results;
  use summary/vrsummary or vrpentries instead.

Results
- Results above {max_rows} rows come back with truncated = true and are
  incomplete. Aggregate or filter instead of retrying the same query.
- Use single quotes for string literals; double quotes are rejected in aggregate SQL.
