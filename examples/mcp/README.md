# GUFI MCP Server

An MCP server, built on the official Python SDK `MCPServer` (mcp 2.x), that lets an
agent discover GUFI indexes and run aggregate queries over them through `gufi_vt`.

| File | Purpose |
| ---- | ------- |
| `gufi_mcp_server.py` | Server setup and the MCP tools |
| `gufi_mcp_util.py` | Helpers: configuration, schema and hints, SQL validation, `gufi_vt` execution |
| `gufi_mcp_client.py` | Demo client that uses the tools the way an agent would |
| `primer.md` | Instructions the agent receives when the session starts |
| `schema_hints.json` | Column hints, path column hints and GUFI SQL function catalog (`SCHEMAFILE`) |
| `etc/migrate_rollup_schema.py` | Upgrades indexes from `rollupscore` to the `canrollup`/`isrolledup` schema |
| `tests/` | Offline validation tests |

## Prerequisites

- GUFI built and installed: `gufi_query` on the PATH and the `gufi_vt` SQLite extension
- One or more GUFI indexes under one parent directory
- Python 3.10+ with [uv](https://docs.astral.sh/uv/)

## Configure

```bash
cp .env.example .env
```

| Variable | Purpose |
| -------- | ------- |
| `SCHEMAFILE` | Path of `schema_hints.json` |
| `GUFIVTLIB` | Path of the `gufi_vt` SQLite extension on this host (no file extension) |
| `GUFI_INDEX_ROOT` | Parent directory of the GUFI indexes, on the host that runs `gufi_query` |
| `GUFI_REMOTE_CMD` | Optional command that runs `gufi_query` on another host, e.g. `ssh` (see [Remote GUFI host](#remote-gufi-host)) |
| `GUFI_REMOTE_ARGS` | Arguments for `GUFI_REMOTE_CMD`, shell-quoted, e.g. `-p 2222 user@gufi-host` |
| `GUFI_SOURCE_ROOT` | Optional parent of the indexed source trees; enables the `spath` column |
| `GUFI_MCP_THREADS` | `gufi_query` threads per aggregate (default: CPU count of this host) |
| `GUFI_MCP_TOOL_TIMEOUT` | Seconds before a query is stopped (default 300) |
| `GUFI_MCP_MAX_ROWS` | Rows returned before a result is truncated (default 5000) |
| `GUFI_MCP_CACHE_TTL` | Seconds to reuse index lists, treesummary checks and schema metadata (default 300; 0 disables) |
| `MCPTRANSPORT` | `stdio` (default) or `streamable-http` |
| `MCPSRVHOST` / `MCPSRVPORT` | Bind address for `streamable-http` |

## Install

```bash
uv sync
```

## Run the server

```bash
uv run python3 gufi_mcp_server.py
```

With `MCPTRANSPORT=streamable-http` the server listens at `http://127.0.0.1:8000/mcp`.

## Run the demo client

```bash
uv run python3 gufi_mcp_client.py [--index vault] [--remote-cmd ssh --remote-args user@host]
```

The client starts the server over stdio, lists its tools, calls `gufi_indexes`,
`gufi_schemas`, `gufi_functions` and `gufi_function`, and runs two aggregates (total
file size, largest files). `--remote-index-root` sets `GUFI_INDEX_ROOT` for a GUFI host
that keeps its indexes elsewhere.

## Tests

```bash
uv run --group dev pytest tests
```

## MCP tools

| Tool | Description |
| ---- | ----------- |
| `gufi_indexes` | Indexes under `GUFI_INDEX_ROOT` and whether each has a treesummary table |
| `gufi_schemas` | `all` for table and view names, or one table's columns, types and hints |
| `gufi_functions` | GUFI SQL functions with their signatures |
| `gufi_function` | One function's signature, behavior, applicable columns and an example |
| `aggregate_sql_query` | Run a per_directory / partial / final pipeline over an index through `gufi_vt` |

`aggregate_sql_query` validates the whole pipeline before anything runs: each stage
must be one `SELECT`, read the tables and columns the previous stage provides, and
match its declared shape. Ordering and limits belong in `final_sql` (except a top-N
prefilter), and functions that run shell commands (`strop`, `intop`, `blobop`) are
rejected.

### Example tool call

```python
await client.call_tool("aggregate_sql_query", {"query": {
    "index": "vault",
    "per_directory_shape": "size INT64",
    "per_directory_sql": ["SELECT size FROM vrpentries WHERE type = 'f'"],
    "partial_shape": "files INT64, bytes INT64",
    "partial_sql": "SELECT COUNT(*), SUM(size) FROM per_directory",
    "final_sql": "SELECT SUM(files) AS files, SUM(bytes) AS bytes FROM partial",
}})
```

## Paths

Paths use GUFI's command-line form: the index name, then the path inside the index
(`vault/projects/report.txt`), i.e. relative to `GUFI_INDEX_ROOT`.

In SQL, agents never see `sname`, `sroll` or `rpath()`. The rollup-aware views get
path columns instead:

| View | Column | Value |
| ---- | ------ | ----- |
| `vrpentries` | `path` | full path of the file or link |
| `vrpentries` | `dirpath` | full path of its directory |
| `vrsummary`, `vrsummarylong` | `path` | full path of the directory |
| all three | `spath` | path on the source file system (only with `GUFI_SOURCE_ROOT`) |

`aggregate_sql_query` replaces each index-table reference in per_directory_sql that uses path columns with a
derived table computed by GUFI itself, e.g.
`(SELECT 'idx' || substr(rpath(sname, sroll, name), N) AS path, * FROM vrpentries) AS vrpentries`,
and leaves the rest of the SQL unchanged; `spath` uses GUFI's `spath()` with
`p=<GUFI_SOURCE_ROOT>/<index>`. Index `<GUFI_INDEX_ROOT>/<name>` is assumed to have
been built from `<GUFI_SOURCE_ROOT>/<name>`, as `gufi_dir2index` names it.

## Remote GUFI host

Every index read (index list, treesummary check, schema introspection,
`aggregate_sql_query`) goes through the `gufi_vt` SQLite extension, which runs
`gufi_query`. Without `GUFI_REMOTE_CMD`, `gufi_query` runs on this host. With it,
`gufi_vt` runs `GUFI_REMOTE_CMD GUFI_REMOTE_ARGS 'gufi_query ...'` and reads the
results back, so the GUFI host needs only GUFI installed: no Python and no MCP code.

```bash
GUFI_REMOTE_CMD='ssh'
GUFI_REMOTE_ARGS='-p 2222 user@gufi-host'
GUFI_INDEX_ROOT='/path/on/gufi-host/indexes'
```

- This host still needs `GUFIVTLIB`, the extension that sends the command.
- The GUFI host needs `gufi_query` on the PATH of a non-interactive login
  (`ssh user@gufi-host 'command -v gufi_query'` must print it).
- With `ssh`, the server adds `-n` (gufi_vt does not redirect the child's stdin, so
  ssh would read the MCP stdio stream) and `-o BatchMode=yes` (no password prompts)
  unless you pass them. Use key-based authentication.
- `gufi_vt` sends the query to the remote shell as one string, so index paths may
  use only letters, digits and `. _ + - /`, and aggregate SQL sent remotely may not
  contain `$`, `` ` `` or `\`.
- A failed connection reaches the server only as a generic SQLite read error; the
  server adds the remote command to the message.
- On timeout the server kills its `ssh` child; a `gufi_query` already running on the
  GUFI host may run until it notices the closed connection.
