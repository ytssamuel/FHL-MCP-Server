"""
search_bible / search_bible_advanced 的 total_count 測試

FHL se.php 的 record_count 是「這次回傳了幾筆」，會被 limit、offset 截斷
（實測：石榴共 31 節，limit=1 回 1、limit=5 回 5、offset=20 回 11）。
只有 count_only 且不帶 limit、offset=0 時才是真實總數。

這裡的 FakeFHLSearch 依上述行為模擬上游，確認工具回傳的 total_count
是真實總數，不會被 limit 截斷。
"""
import pytest
from unittest.mock import patch, MagicMock

from src.fhl_bible_mcp.tools.search import search_bible, search_bible_advanced


class FakeFHLSearch:
    """模擬 se.php：record_count = 實際回傳筆數。"""

    def __init__(self, total: int):
        self.total = total
        self.calls = []

    async def search_bible(self, *, limit=None, offset=0, count_only=False, **kwargs):
        self.calls.append(dict(limit=limit, offset=offset, count_only=count_only, **kwargs))
        remaining = max(self.total - offset, 0)
        returned = remaining if limit is None else min(remaining, limit)
        if count_only:
            return {"status": "success", "record_count": returned, "record": []}
        records = [
            {
                "chineses": "民",
                "engs": "Num",
                "chap": 13,
                "sec": offset + i + 1,
                "bible_text": f"第 {offset + i + 1} 筆",
            }
            for i in range(returned)
        ]
        return {"status": "success", "record_count": returned, "record": records}


def patched(fake: FakeFHLSearch):
    """把 tools.search 裡的 FHLAPIEndpoints 換成 fake。"""
    cls = MagicMock()
    cls.return_value.__aenter__.return_value = fake
    cls.return_value.__aexit__.return_value = False
    return patch("src.fhl_bible_mcp.tools.search.FHLAPIEndpoints", cls)


@pytest.mark.asyncio
async def test_count_only_ignores_limit():
    """count_only 不受 limit 影響（原本 limit=1 會回 1）"""
    fake = FakeFHLSearch(total=31)
    with patched(fake):
        result = await search_bible(query="石榴", count_only=True, limit=1, offset=5)

    assert result["total_count"] == 31
    count_call = next(c for c in fake.calls if c["count_only"])
    assert count_call["limit"] is None
    assert count_call["offset"] == 0


@pytest.mark.asyncio
async def test_count_only_default_limit_not_capped_at_50():
    """預設 limit=50 時，count_only 不會卡在 50（原本葡萄 205 節只回 50）"""
    fake = FakeFHLSearch(total=205)
    with patched(fake):
        result = await search_bible(query="葡萄", count_only=True)

    assert result["total_count"] == 205


@pytest.mark.asyncio
async def test_full_first_page_reports_true_total():
    """第一頁被 limit 填滿：total_count 是真實總數，has_more 為 True"""
    fake = FakeFHLSearch(total=205)
    with patched(fake):
        result = await search_bible(query="葡萄", limit=50)

    assert result["total_count"] == 205
    assert result["returned_count"] == 50
    assert len(result["results"]) == 50
    assert result["has_more"] is True


@pytest.mark.asyncio
async def test_partial_first_page_needs_no_extra_call():
    """第一頁沒填滿：回傳筆數就是總數，不多打一次 API"""
    fake = FakeFHLSearch(total=31)
    with patched(fake):
        result = await search_bible(query="石榴", limit=50)

    assert result["total_count"] == 31
    assert result["has_more"] is False
    assert len(fake.calls) == 1


@pytest.mark.asyncio
async def test_small_limit_reports_true_total():
    """limit=1：total_count 仍是 31，不是 1"""
    fake = FakeFHLSearch(total=31)
    with patched(fake):
        result = await search_bible(query="石榴", limit=1)

    assert result["total_count"] == 31
    assert result["returned_count"] == 1
    assert result["has_more"] is True


@pytest.mark.asyncio
async def test_offset_page_reports_true_total():
    """offset=20：回傳 11 筆，total_count 仍是 31（原本回 11）"""
    fake = FakeFHLSearch(total=31)
    with patched(fake):
        result = await search_bible(query="石榴", limit=50, offset=20)

    assert result["returned_count"] == 11
    assert result["total_count"] == 31
    assert result["has_more"] is False
    assert result["results"][0]["verse"] == 21


@pytest.mark.asyncio
async def test_last_page_with_exact_fit():
    """剛好整除的最後一頁：has_more 為 False"""
    fake = FakeFHLSearch(total=100)
    with patched(fake):
        result = await search_bible(query="神", limit=50, offset=50)

    assert result["returned_count"] == 50
    assert result["total_count"] == 100
    assert result["has_more"] is False


@pytest.mark.asyncio
async def test_no_matches():
    """沒有結果：total_count 為 0"""
    fake = FakeFHLSearch(total=0)
    with patched(fake):
        result = await search_bible(query="香蕉")

    assert result["total_count"] == 0
    assert result["results"] == []
    assert result["has_more"] is False


@pytest.mark.asyncio
async def test_count_keeps_search_filters():
    """另外查總數時，帶的 query / scope / version / search_type 要和搜尋時一致"""
    fake = FakeFHLSearch(total=120)
    with patched(fake):
        await search_bible(query="G26", search_type="greek_number", scope="nt", version="kjv", limit=10)

    page_call, count_call = fake.calls
    for key in ("query", "search_type", "scope", "version"):
        assert count_call[key] == page_call[key]
    assert count_call["count_only"] is True


@pytest.mark.asyncio
async def test_advanced_range_reports_true_total():
    """進階搜尋（書卷範圍）：total_count 是範圍內的真實總數，查總數時保留範圍"""
    fake = FakeFHLSearch(total=75)
    with patched(fake), patch("src.fhl_bible_mcp.tools.search.BookNameConverter") as conv:
        conv.get_book_id = MagicMock(side_effect=[1, 5])
        result = await search_bible_advanced(query="神", range_start="創", range_end="申", limit=20)

    assert result["total_count"] == 75
    assert result["returned_count"] == 20
    assert result["has_more"] is True
    count_call = next(c for c in fake.calls if c["count_only"])
    assert count_call["count_only"] is True
    assert count_call["scope"] == "range"
    assert (count_call["range_start"], count_call["range_end"]) == (1, 5)


class ScriptAwareFake(FakeFHLSearch):
    """模擬 gb 行為：只有字體對的時候才查得到（simplified_hits 為 True 表示只有簡體查得到）。"""

    def __init__(self, total: int, simplified_hits: bool):
        super().__init__(total)
        self.simplified_hits = simplified_hits

    async def search_bible(self, *, use_simplified=False, **kwargs):
        if bool(use_simplified) != self.simplified_hits:
            self.calls.append(dict(use_simplified=use_simplified, miss=True, **kwargs))
            return {"status": "success", "record_count": 0, "record": []}
        return await super().search_bible(use_simplified=use_simplified, **kwargs)


@pytest.mark.asyncio
async def test_simplified_query_retries_with_gb1():
    """簡體關鍵字送到繁體模式（gb=0）查無時，自動改用 gb=1 再查並附註"""
    fake = ScriptAwareFake(total=4, simplified_hits=True)
    with patched(fake):
        result = await search_bible(query="枣", limit=50)

    assert result["total_count"] == 4
    assert result["use_simplified"] is True
    assert "簡體" in result["note"]
    assert fake.calls[0]["use_simplified"] is False


@pytest.mark.asyncio
async def test_traditional_query_with_simplified_flag_retries_gb0():
    """use_simplified=True 卻送繁體字：改用 gb=0 查到"""
    fake = ScriptAwareFake(total=2, simplified_hits=False)
    with patched(fake):
        result = await search_bible(query="蘋果", use_simplified=True)

    assert result["total_count"] == 2
    assert result["use_simplified"] is False
    assert "note" in result


@pytest.mark.asyncio
async def test_no_retry_for_strongs_or_english():
    """原文編號與英文關鍵字不做字體重試"""
    for query, stype in (("G26", "greek_number"), ("banana", "keyword")):
        fake = ScriptAwareFake(total=5, simplified_hits=True)
        with patched(fake):
            result = await search_bible(query=query, search_type=stype)
        assert result["total_count"] == 0
        assert all(c["use_simplified"] is False for c in fake.calls)
        assert "查無" in result["note"]


@pytest.mark.asyncio
async def test_count_only_returns_sample_results():
    """count_only 附上前 3 筆出處，讓模型引用時有依據"""
    fake = FakeFHLSearch(total=30)
    with patched(fake):
        result = await search_bible(query="愛", count_only=True)

    assert result["total_count"] == 30
    assert len(result["sample_results"]) == 3
    assert "results" not in result


@pytest.mark.asyncio
async def test_advanced_count_only_and_greek_alias():
    """search_bible_advanced 支援 count_only，search_type 接受 greek 別名"""
    fake = FakeFHLSearch(total=30)
    with patched(fake), patch("src.fhl_bible_mcp.tools.search.BookNameConverter") as conv:
        conv.get_book_id = MagicMock(side_effect=[62, 62])
        result = await search_bible_advanced(
            query="G26", search_type="greek", range_start="約一", range_end="約一", count_only=True
        )

    assert result["total_count"] == 30
    count_call = next(c for c in fake.calls if c["count_only"])
    assert count_call["search_type"] == "greek_number"
    assert count_call["scope"] == "range"
    assert (count_call["range_start"], count_call["range_end"]) == (62, 62)


def test_book_id_accepts_aliases():
    """進階搜尋的書卷範圍接受「約一」與簡體縮寫"""
    from src.fhl_bible_mcp.tools.search import _book_id
    assert _book_id("約一") == 62
    assert _book_id("约三") == 64
    assert _book_id("创") == 1
    assert _book_id("启") == 66
    assert _book_id("Gen") == 1
    assert _book_id("不存在") is None


@pytest.mark.asyncio
async def test_advanced_response_names_the_books_searched():
    """回應要寫出實際搜尋的書卷名稱，模型才看得出 range_end=63 多查了約翰二書"""
    fake = FakeFHLSearch(total=35)
    with patched(fake):
        result = await search_bible_advanced(query="愛", range_start=62, range_end=63, count_only=True)

    assert result["range"]["books"] == "約翰一書 至 約翰二書"
    fake = FakeFHLSearch(total=30)
    with patched(fake):
        result = await search_bible_advanced(query="愛", range_start="約一", range_end="約一", count_only=True)
    assert result["range"]["books"] == "約翰一書"
