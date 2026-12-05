#!/usr/bin/env python3
# This file is part of GUFI, which is part of MarFS, which is released
# under the BSD license.
#
#
# Copyright (c) 2017, Los Alamos National Security (LANS), LLC
# All rights reserved.
#
# Redistribution and use in source and binary forms, with or without modification,
# are permitted provided that the following conditions are met:
#
# 1. Redistributions of source code must retain the above copyright notice, this
# list of conditions and the following disclaimer.
#
# 2. Redistributions in binary form must reproduce the above copyright notice,
# this list of conditions and the following disclaimer in the documentation and/or
# other materials provided with the distribution.
#
# 3. Neither the name of the copyright holder nor the names of its contributors
# may be used to endorse or promote products derived from this software without
# specific prior written permission.
#
# THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND
# ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED
# WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE DISCLAIMED.
# IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT,
# INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING,
# BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE,
# DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF
# LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE
# OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF
# ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
#
#
# From Los Alamos National Security, LLC:
# LA-CC-15-039
#
# Copyright (c) 2017, Los Alamos National Security, LLC All rights reserved.
# Copyright 2017. Los Alamos National Security, LLC. This software was produced
# under U.S. Government contract DE-AC52-06NA25396 for Los Alamos National
# Laboratory (LANL), which is operated by Los Alamos National Security, LLC for
# the U.S. Department of Energy. The U.S. Government has rights to use,
# reproduce, and distribute this software.  NEITHER THE GOVERNMENT NOR LOS
# ALAMOS NATIONAL SECURITY, LLC MAKES ANY WARRANTY, EXPRESS OR IMPLIED, OR
# ASSUMES ANY LIABILITY FOR THE USE OF THIS SOFTWARE.  If software is
# modified to produce derivative works, such modified software should be
# clearly marked, so as not to confuse it with the version available from
# LANL.
#
# THIS SOFTWARE IS PROVIDED BY LOS ALAMOS NATIONAL SECURITY, LLC AND CONTRIBUTORS
# "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO,
# THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
# ARE DISCLAIMED. IN NO EVENT SHALL LOS ALAMOS NATIONAL SECURITY, LLC OR
# CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL,
# EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT
# OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS
# INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN
# CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING
# IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY
# OF SUCH DAMAGE.



"""GUFI MCP server: the tools an agent uses to discover and query GUFI indexes."""

import os
from pathlib import Path
from typing import Annotated, Any

from dotenv import load_dotenv
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ResourceError
from pydantic import Field

import gufi_mcp_util as util
from gufi_mcp_util import GufiAggregateQuery, GufiQueryResult

load_dotenv()

MCPTRANSPORT = os.getenv("MCPTRANSPORT", "stdio").strip()
MCPSRVHOST = os.getenv("MCPSRVHOST", "127.0.0.1").strip()
MCPSRVPORT = int(os.getenv("MCPSRVPORT", "8000"))

# Instructions the agent receives when the session starts.
PRIMER = (Path(__file__).resolve().parent / "primer.md").read_text(encoding="utf-8").format(max_rows=util.MAX_ROWS)

mcp = MCPServer(name="gufi-mcp", instructions=PRIMER)


@mcp.tool(description="""Run a GUFI per_directory / partial / final pipeline over an index and return the rows of final_sql.

per_directory_sql runs once per directory, partial_sql merges each thread's rows into the partial table,
and final_sql combines those partial results once. Use gufi_indexes for the index name and gufi_schemas with a table name for column names before
writing the pipeline.""")
def aggregate_sql_query(
        query: Annotated[GufiAggregateQuery, Field(description="The aggregate pipeline to run.")],
) -> GufiQueryResult:
    return util.run_aggregate(query)


@mcp.tool()
def gufi_indexes() -> list[dict[str, Any]]:
    """Available GUFI indexes and whether each has treesummary data."""
    try:
        return [{"index": index, "treesummary": util.has_treesummary(index)} for index in util.get_gufi_indexes()]
    except util.GufiError as e:
        raise ResourceError(str(e)) from e


@mcp.tool(description="Use 'all' for every table and view name with its type, or a table/view name for "
                      "its columns, types, and hints.")
def gufi_schemas(
        schema: Annotated[str, Field(description="'all' for schemas, enter schema for details.")],
) -> dict[str, Any]:
    try:
        if schema == "all":
            return util.list_schema_objects()
        return util.describe_schema_object(schema)
    except util.GufiError as e:
        raise ResourceError(str(e)) from e


@mcp.tool()
def gufi_functions() -> dict[str, str]:
    """GUFI SQL functions usable in every aggregate stage, with their signatures."""
    return util.list_functions()


@mcp.tool()
def gufi_function(name: str) -> dict[str, Any]:
    """One GUFI SQL function: signature, behavior, columns it applies to, and an example."""
    try:
        return util.describe_function(name)
    except util.GufiError as e:
        raise ResourceError(str(e)) from e


if __name__ == "__main__":
    if MCPTRANSPORT == "stdio":
        mcp.run(transport="stdio")
    else:
        mcp.run(transport=MCPTRANSPORT, host=MCPSRVHOST, port=MCPSRVPORT)
