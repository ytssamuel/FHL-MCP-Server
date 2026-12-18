"""
次經、使徒教父的書卷編號要和 FHL 一致。

標準答案來自 FHL API 實際回傳（qsub.php / qaf.php 每個 bid 第 1 章第 1 節的書名與經文），
不是來自 MCP 自己的對照表。
"""
import json
import pytest
from unittest.mock import AsyncMock, MagicMock

from fhl_bible_mcp.utils.booknames import BookNameConverter
from fhl_bible_mcp.tools import apocrypha, apostolic_fathers

# FHL 實際編號：書名寫法 -> bid
APOCRYPHA_TRUTH = {
    "瑪加伯上": 101, "1 Maccabees": 101, "瑪加伯下": 102, "2 Maccabees": 102,
    "多比傳": 103, "多俾亞傳": 103, "Tobit": 103,
    "猶滴傳": 104, "友弟德傳": 104, "Judith": 104,
    "便西拉智訓": 105, "德訓篇": 105, "Sirach": 105,
    "所羅門智訓": 106, "智慧篇": 106, "Wisdom": 106,
    "以斯拉上": 107, "以斯拉下": 108, "巴錄書": 109, "耶利米書信": 110,
    "瑪拿西禱詞": 111, "三童歌": 112, "蘇撒拿傳": 113, "比勒與大龍": 114, "以斯帖補篇": 115,
}
FATHERS_TRUTH = {
    "革利免前書": 201, "革利免一書": 201, "革利免後書": 202,
    "伊格那丟致以弗所人書": 203, "伊格那丟致馬內夏人書": 204, "伊格那丟致他拉勒人書": 205,
    "伊格那丟致羅馬人書": 206, "伊格那丟致非拉鐵非人書": 207, "伊格那丟致士每拿人書": 208,
    "伊格那丟致坡旅甲書": 209, "坡旅甲致腓立比人書": 210, "坡旅甲殉道記": 211,
    "十二使徒遺訓": 212, "Didache": 212, "巴拿巴書信": 213, "巴拿巴書": 213,
    "黑馬牧人書": 214, "致丟格那妥書": 215, "帕皮亞殘篇": 216, "眾長老的傳統": 217,
}


def test_apocrypha_names_resolve_to_fhl_ids():
    wrong = {n: BookNameConverter.get_book_id(n) for n, bid in APOCRYPHA_TRUTH.items()
             if BookNameConverter.get_book_id(n) != bid}
    assert not wrong, wrong


def test_apostolic_fathers_names_resolve_to_fhl_ids():
    wrong = {n: BookNameConverter.get_book_id(n) for n, bid in FATHERS_TRUTH.items()
             if BookNameConverter.get_book_id(n) != bid}
    assert not wrong, wrong


def _listed(handler):
    import asyncio
    out = asyncio.run(handler(MagicMock(), {}))
    text = out[0]["text"].strip("`json\n")
    return json.loads(text)["books"]


def test_list_apocrypha_books_lists_all_15():
    books = _listed(apocrypha.handle_list_apocrypha_books)
    assert [b["id"] for b in books] == list(range(101, 116))
    assert {b["id"]: b["name_zh"] for b in books}[103] == "多比傳"


def test_list_apostolic_fathers_books_lists_all_17():
    books = _listed(apostolic_fathers.handle_list_apostolic_fathers_books)
    assert [b["id"] for b in books] == list(range(201, 218))
    assert {b["id"]: b["name_zh"] for b in books}[212] == "十二使徒遺訓"


@pytest.mark.asyncio
async def test_verse_display_name_matches_requested_book():
    """回應裡的書名要是實際查到的那一卷（103=多比傳），不是 MCP 舊表的名字"""
    api = MagicMock()
    api.get_apocrypha_verse = AsyncMock(return_value={
        "status": "success", "record_count": 1,
        "record": [{"bid": 103, "chap": 1, "sec": 1, "bible_text": "這書是多比的自述。"}]})
    out = await apocrypha.handle_get_apocrypha_verse(api, {"book": "Tobit", "chapter": 1, "verse": "1"})
    data = json.loads(out[0]["text"].strip("`json\n"))
    assert data["book"] == "多比傳"


class CappingSearchAPI:
    """模擬 FHL sesub/seaf：record_count = 這次回傳筆數；只有 count_only 才是真實總數。"""

    def __init__(self, total):
        self.total = total

    async def _search(self, query, limit=None, offset=0, count_only=False):
        n = max(self.total - offset, 0)
        n = n if limit is None else min(n, limit)
        if count_only:
            return {"status": "success", "record_count": self.total, "record": []}
        recs = [{"bid": 106, "chap": 1, "sec": offset + i + 1, "bible_text": "…"} for i in range(n)]
        return {"status": "success", "record_count": n, "record": recs}

    search_apocrypha = _search
    search_apostolic_fathers = _search


@pytest.mark.asyncio
async def test_search_apocrypha_total_not_capped_by_limit():
    """次經「智慧」實際 213 節；limit=5 時 total_count 仍要是 213"""
    out = await apocrypha.handle_search_apocrypha(CappingSearchAPI(213), {"query": "智慧", "limit": 5})
    data = json.loads(out[0]["text"].strip("`json\n"))
    assert data["total_count"] == 213 and data["returned_count"] == 5


@pytest.mark.asyncio
async def test_search_apostolic_fathers_total_not_capped_by_limit():
    """使徒教父「主教」實際 64 節；limit=5 時 total_count 仍要是 64"""
    out = await apostolic_fathers.handle_search_apostolic_fathers(CappingSearchAPI(64), {"query": "主教", "limit": 5})
    data = json.loads(out[0]["text"].strip("`json\n"))
    assert data["total_count"] == 64 and data["returned_count"] == 5


# 舊版用的簡寫（多、友、智、德、革…）在次經／使徒教父的查詢裡要繼續可用，
# 而且要對到正確的書；但一般書卷查詢的「多」仍然是提多書。
OLD_SHORT_CODES = {
    "多": 103, "友": 104, "加上": 101, "加下": 102, "智": 106, "德": 105,
    "但禱": 112, "但蘇": 113, "但龍": 114,
    "Sir": 105, "PrAzar": 112, "AddEsth": 115,
    "革": 201, "革後": 202, "伊格": 203, "坡": 210, "巴拿": 213, "十訓": 212, "帕皮": 216,
    "1Clem": 201, "Ign": 203, "Pol": 210, "Barn": 213, "Did": 212, "Herm": 214,
}


def test_old_short_codes_resolve_inside_deutero_lookups():
    from fhl_bible_mcp.utils.booknames import get_deutero_book_id
    for name, bid in OLD_SHORT_CODES.items():
        lo, hi = (101, 115) if bid < 200 else (201, 217)
        assert get_deutero_book_id(name, lo, hi) == bid, name


def test_old_short_codes_do_not_change_bible_lookup():
    assert BookNameConverter.get_book_id("多") == 56   # 提多書
    assert BookNameConverter.get_book_id("巴") != 56


def test_endpoint_accepts_old_short_code():
    import asyncio
    from fhl_bible_mcp.api.endpoints import FHLAPIEndpoints

    seen = {}

    class Probe(FHLAPIEndpoints):
        async def _make_request(self, endpoint, params=None, **kw):
            seen.update(params or {})
            return {"status": "success", "record_count": 0, "record": []}

    asyncio.run(Probe(use_cache=False).get_apocrypha_verse(book="多", chapter=1, verse="1"))
    assert str(seen.get("bid")) == "103"
