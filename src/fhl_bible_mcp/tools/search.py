"""
搜尋 MCP Tools

提供聖經搜尋功能的 MCP 工具函數。
"""

from typing import Optional, Dict, Any, List
from ..api.endpoints import FHLAPIEndpoints
from ..utils.booknames import BookNameConverter
from ..utils.errors import DataParseError, InvalidParameterError, VersionNotFoundError


async def _count_matches(api: FHLAPIEndpoints, **search_kwargs: Any) -> int:
    """
    取得符合條件的真實總筆數。

    FHL se.php 的 record_count 是「這次回傳了幾筆」，會被 limit 與 offset 截斷；
    只有 count_only 且不帶 limit、offset=0 時，它才是真實總數。
    """
    response = await api.search_bible(
        **search_kwargs, limit=None, offset=0, count_only=True
    )
    return int(response["record_count"])


async def _total_for_page(
    api: FHLAPIEndpoints, returned: int, limit: int, offset: int, **search_kwargs: Any
) -> int:
    """
    算出分頁搜尋的真實總數。

    第一頁沒有填滿 limit 時，回傳的筆數就是全部，不必再查一次；
    否則（頁面填滿或 offset > 0）另外用 count_only 查真實總數。
    """
    if offset == 0 and limit and returned < limit:
        return returned
    return await _count_matches(api, **search_kwargs)


def _book_id(name: Any) -> Optional[int]:
    """書卷名稱轉編號；先試直接對照，再用別名表（簡體、「約一」等寫法）。"""
    name = str(name).strip()
    book_id = BookNameConverter.get_book_id(name)
    if book_id:
        return book_id
    normalized = BookNameConverter.normalize_book_name(name)
    return BookNameConverter.get_book_id(normalized) if normalized else None


def _has_cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in text)


def _format(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [
        {
            "book": r["chineses"],
            "book_eng": r["engs"],
            "chapter": r["chap"],
            "verse": r["sec"],
            "text": r["bible_text"],
        }
        for r in records
    ]


SAMPLE_SIZE = 3


async def _run_search(
    api: FHLAPIEndpoints,
    search_kwargs: Dict[str, Any],
    limit: int,
    offset: int,
    count_only: bool,
) -> Dict[str, Any]:
    """
    執行搜尋，回傳 total_count / results / 字體資訊。

    FHL se.php 只用 gb 指定的字體比對關鍵字：gb=0 只認繁體、gb=1 只認簡體。
    關鍵字是中文而查無結果時，自動用另一種字體再查一次，
    讓模型送錯字體（例如用「枣」查和合本）也查得到。
    """

    async def attempt(simplified: bool) -> Dict[str, Any]:
        kw = dict(search_kwargs, use_simplified=simplified)
        if count_only:
            total = await _count_matches(api, **kw)
            sample: List[Dict[str, Any]] = []
            if total:
                resp = await api.search_bible(**kw, limit=SAMPLE_SIZE, offset=0, count_only=False)
                sample = _format(resp.get("record") or [])
            return {"total": total, "results": sample}
        resp = await api.search_bible(**kw, limit=limit, offset=offset, count_only=False)
        records = resp.get("record") or []
        total = await _total_for_page(api, len(records), limit, offset, **kw)
        return {"total": total, "results": _format(records)}

    asked = bool(search_kwargs.get("use_simplified"))
    out = await attempt(asked)
    out["use_simplified"] = asked
    if (
        out["total"] == 0
        and search_kwargs.get("search_type", "keyword") == "keyword"
        and _has_cjk(search_kwargs["query"])
    ):
        retry = await attempt(not asked)
        if retry["total"]:
            retry["use_simplified"] = not asked
            tried, used = ("簡體", "繁體") if asked else ("繁體", "簡體")
            retry["note"] = (
                f"以{tried}字比對查無，已改用{used}字比對查到結果；回傳的經文是{used}。"
            )
            return retry
    if out["total"] == 0:
        out["note"] = (
            "查無。和合本等中文版本請用中文關鍵字（繁簡皆可）；英文關鍵字請改用 version='kjv'。"
            "關鍵字是子字串比對，可試試較短或不同的寫法。"
        )
    return out


async def _search_or_version_error(api, search_kwargs, limit, offset, count_only):
    """版本代碼錯時 FHL 回 XML（Fail:xxx not found），轉成清楚的版本錯誤。"""
    try:
        return await _run_search(api, search_kwargs, limit, offset, count_only)
    except DataParseError as e:
        if "Fail" in str(e.raw_data or ""):
            raise VersionNotFoundError(search_kwargs["version"]) from e
        raise


def _response(out: Dict[str, Any], base: Dict[str, Any], count_only: bool,
              limit: int, offset: int) -> Dict[str, Any]:
    resp = {"total_count": out["total"], **base}
    if count_only:
        resp["sample_results"] = out["results"]
    else:
        resp.update(
            returned_count=len(out["results"]),
            has_more=offset + len(out["results"]) < out["total"],
            limit=limit,
            offset=offset,
            results=out["results"],
        )
    resp["use_simplified"] = out["use_simplified"]
    if "note" in out:
        resp["note"] = out["note"]
    return resp


async def search_bible(
    query: str,
    search_type: str = "keyword",
    scope: str = "all",
    version: str = "unv",
    limit: int = 50,
    offset: int = 0,
    use_simplified: bool = False,
    count_only: bool = False,
) -> Dict[str, Any]:
    """
    在聖經中搜尋關鍵字或原文編號

    Args:
        query: 搜尋內容（關鍵字或原文編號）；關鍵字是子字串比對
        search_type: "keyword" / "greek_number" / "hebrew_number"
        scope: "all" / "ot" / "nt"
        version: 聖經版本代碼（預設 unv 和合本）
        limit: 最多返回筆數
        offset: 跳過筆數（用於分頁）
        use_simplified: True 時以簡體比對關鍵字並回傳簡體經文；查無時自動改用另一種字體
        count_only: 只回傳總數，外加前 3 筆出處（sample_results）

    Returns:
        搜尋結果字典

    Raises:
        InvalidParameterError: 參數錯誤
    """
    if search_type not in ("keyword", "greek_number", "hebrew_number"):
        raise InvalidParameterError(
            parameter="search_type",
            value=search_type,
            reason="無效的搜尋類型，應為 'keyword', 'greek_number', 或 'hebrew_number'"
        )
    if scope not in ("all", "nt", "ot"):
        raise InvalidParameterError(
            parameter="scope",
            value=scope,
            reason="無效的搜尋範圍，應為 'all', 'ot', 或 'nt'"
        )

    search_kwargs = dict(
        query=query, search_type=search_type, scope=scope, version=version,
        use_simplified=use_simplified,
    )
    async with FHLAPIEndpoints() as api:
        out = await _search_or_version_error(api, search_kwargs, limit, offset, count_only)

    base = {"query": query, "search_type": search_type, "scope": scope}
    return _response(out, base, count_only, limit, offset)


async def search_bible_advanced(
    query: str,
    search_type: str = "keyword",
    range_start: Optional[str] = None,
    range_end: Optional[str] = None,
    version: str = "unv",
    limit: int = 50,
    offset: int = 0,
    use_simplified: bool = False,
    count_only: bool = False,
) -> Dict[str, Any]:
    """
    進階聖經搜尋（支援指定書卷範圍）

    Args:
        query: 搜尋內容
        search_type: "keyword" / "greek_number" / "hebrew_number"（也接受 "greek" / "hebrew"）
        range_start: 起始書卷（編號 1-66、"創" 或 "Gen"）
        range_end: 結束書卷（編號 1-66、"啟" 或 "Rev"）
        version: 聖經版本代碼
        limit: 最多返回筆數
        offset: 跳過筆數
        use_simplified: 同 search_bible
        count_only: 同 search_bible

    Returns:
        搜尋結果字典

    Raises:
        InvalidParameterError: 參數錯誤
    """
    if not range_start or not range_end:
        return await search_bible(
            query=query,
            search_type={"greek": "greek_number", "hebrew": "hebrew_number"}.get(search_type, search_type),
            scope="all",
            version=version,
            limit=limit,
            offset=offset,
            use_simplified=use_simplified,
            count_only=count_only,
        )

    start_id = _book_id(range_start)
    end_id = _book_id(range_end)

    if not start_id or not end_id:
        raise InvalidParameterError(
            parameter="range",
            value=f"{range_start} - {range_end}",
            reason="無效的書卷範圍"
        )
    if start_id > end_id:
        raise InvalidParameterError(
            parameter="range",
            value=f"{range_start} > {range_end}",
            reason="起始書卷不能大於結束書卷"
        )
    if search_type not in ("keyword", "greek_number", "hebrew_number", "greek", "hebrew"):
        raise InvalidParameterError(
            parameter="search_type",
            value=search_type,
            reason="無效的搜尋類型，應為 'keyword', 'greek_number', 或 'hebrew_number'"
        )

    search_kwargs = dict(
        query=query,
        search_type={"greek": "greek_number", "hebrew": "hebrew_number"}.get(search_type, search_type),
        scope="range",
        version=version,
        range_start=start_id,
        range_end=end_id,
        use_simplified=use_simplified,
    )
    async with FHLAPIEndpoints() as api:
        out = await _search_or_version_error(api, search_kwargs, limit, offset, count_only)

    first = BookNameConverter.get_chinese_full(str(start_id))
    last = BookNameConverter.get_chinese_full(str(end_id))
    books = first if start_id == end_id else f"{first} 至 {last}"
    base = {"query": query, "search_type": search_type,
            "range": {"start": range_start, "end": range_end, "books": books}}
    return _response(out, base, count_only, limit, offset)
