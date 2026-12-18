"""小寫的 testament（nt / ot）不該被 schema 擋掉——模型常這樣傳。"""
import asyncio

import jsonschema
from mcp.types import ListToolsRequest

from fhl_bible_mcp.server import FHLBibleServer
from fhl_bible_mcp.tools.info import get_book_list


def _schemas():
    srv = FHLBibleServer()
    handler = srv.server.request_handlers[ListToolsRequest]
    res = asyncio.run(handler(ListToolsRequest(method="tools/list")))
    return {t.name: t.inputSchema for t in res.root.tools}


def test_lowercase_testament_passes_schema():
    s = _schemas()
    for name in ("get_book_list", "search_available_versions",
                 "lookup_strongs", "search_strongs_occurrences"):
        for val in ("nt", "ot", "NT", "OT"):
            args = {"testament": val}
            if "strongs" in name:
                args["number"] = 3056
            jsonschema.validate(instance=args, schema=s[name])


def test_get_book_list_lowercase_filters():
    nt = asyncio.run(get_book_list("nt")) if asyncio.iscoroutinefunction(get_book_list) else get_book_list("nt")
    assert nt["total_count"] == 27


def test_list_commentaries_description_mentions_sermons():
    srv = FHLBibleServer()
    handler = srv.server.request_handlers[ListToolsRequest]
    res = asyncio.run(handler(ListToolsRequest(method="tools/list")))
    desc = {t.name: t.description for t in res.root.tools}
    for name in ("list_commentaries", "get_commentary"):
        assert "講道" in desc[name], name
