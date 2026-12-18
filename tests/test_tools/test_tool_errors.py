"""
模型實際送錯參數時，工具要回清楚的錯誤，讓模型知道怎麼改。

案例都來自本機模型評測的工具呼叫紀錄（例如版本代碼填 union、cuv）。
"""
import pytest
from unittest.mock import patch, MagicMock

from src.fhl_bible_mcp.tools.verse import get_bible_verse
from src.fhl_bible_mcp.utils.errors import InvalidParameterError


class FakeVerseAPI:
    """模擬 qb.php：版本代碼錯誤時 FHL 只回 status。"""

    async def get_verse(self, **kwargs):
        return {"status": "Fail:version Error!"}


def patched_verse(fake):
    cls = MagicMock()
    cls.return_value.__aenter__.return_value = fake
    cls.return_value.__aexit__.return_value = False
    return patch("src.fhl_bible_mcp.tools.verse.FHLAPIEndpoints", cls)


@pytest.mark.asyncio
async def test_invalid_version_says_which_code_and_how_to_fix():
    """版本代碼錯（union）：錯誤訊息要指出代碼，並給出正確代碼的例子"""
    with patched_verse(FakeVerseAPI()):
        with pytest.raises(InvalidParameterError) as e:
            await get_bible_verse(book="詩", chapter=23, verse="1", version="union")

    msg = str(e.value)
    assert "union" in msg
    assert "unv" in msg and "list_bible_versions" in msg


class FakeSearchAPI:
    """模擬 se.php：版本代碼錯誤時 FHL 回 XML，client 解析 JSON 失敗。"""

    async def search_bible(self, **kwargs):
        from src.fhl_bible_mcp.utils.errors import DataParseError
        raise DataParseError(
            message="Failed to parse JSON response: Expecting value",
            raw_data="<result><status>Fail:bala not found!</status></result>",
        )


@pytest.mark.asyncio
async def test_search_invalid_version_says_which_code_and_how_to_fix():
    """搜尋時版本代碼錯（bala）：不要回 JSON 解析錯誤，要指出版本代碼"""
    from src.fhl_bible_mcp.tools.search import search_bible
    cls = MagicMock()
    cls.return_value.__aenter__.return_value = FakeSearchAPI()
    cls.return_value.__aexit__.return_value = False
    with patch("src.fhl_bible_mcp.tools.search.FHLAPIEndpoints", cls):
        with pytest.raises(InvalidParameterError) as e:
            await search_bible(query="水果", version="bala")

    msg = str(e.value)
    assert "bala" in msg
    assert "unv" in msg and "list_bible_versions" in msg


class RecordingVerseAPI:
    """記下送給 qb.php 的書卷，回一筆假經文。"""

    def __init__(self):
        self.books = []

    async def get_verse(self, *, book, chapter, verse=None, **kwargs):
        self.books.append(book)
        return {"status": "success", "version": "unv", "v_name": "和合本", "record_count": 1,
                "record": [{"chineses": book, "engs": "Ps", "chap": chapter, "sec": 1, "bible_text": "…"}]}


@pytest.mark.asyncio
async def test_book_name_variants_models_actually_send():
    """模型實際送過的書名寫法：簡體 诗篇 / 诗，都要找到詩篇"""
    for name in ("诗篇", "诗", "Psalms", "詩篇"):
        fake = RecordingVerseAPI()
        with patched_verse(fake):
            await get_bible_verse(book=name, chapter=118, verse="6")
        assert fake.books == ["詩"], name


@pytest.mark.asyncio
async def test_word_analysis_unknown_book_is_a_clear_error_not_a_crash():
    """原文分析查不到書卷：回書卷錯誤，不是 TypeError"""
    from src.fhl_bible_mcp.tools.strongs import get_word_analysis
    from src.fhl_bible_mcp.utils.errors import BookNotFoundError
    with pytest.raises(BookNotFoundError):
        await get_word_analysis(book="不存在的書", chapter=1, verse=1)


@pytest.mark.asyncio
async def test_other_tools_unknown_book_is_a_clear_error_not_a_crash():
    """註釋、書卷資訊、有聲聖經查不到書卷時也一樣回書卷錯誤"""
    from src.fhl_bible_mcp.tools.commentary import get_commentary
    from src.fhl_bible_mcp.tools.info import get_book_info
    from src.fhl_bible_mcp.tools.audio import get_audio_bible
    from src.fhl_bible_mcp.utils.errors import BookNotFoundError
    calls = {
        "get_commentary": lambda: get_commentary(book="不存在的書", chapter=1, verse=1),
        "get_book_info": lambda: get_book_info(book="不存在的書"),
        "get_audio_bible": lambda: get_audio_bible(book="不存在的書", chapter=1),
    }
    for name, call in calls.items():
        try:
            await call()
        except BookNotFoundError:
            continue
        except Exception as e:
            raise AssertionError(f"{name}: {type(e).__name__}: {e}")
        raise AssertionError(f"{name}: 沒有拋出錯誤")


class RecordingWordAPI:
    def __init__(self):
        self.books = []

    async def get_word_analysis(self, *, book, chapter, verse):
        self.books.append(book)
        return {"N": 0, "record": []}


@pytest.mark.asyncio
async def test_word_analysis_accepts_same_book_names_as_verse_tool():
    """原文分析接受模型實際送過的書名：約翰（約翰福音）、简体"""
    from src.fhl_bible_mcp.tools.strongs import get_word_analysis
    for name, expected in (("約翰", "John"), ("约翰福音", "John")):
        fake = RecordingWordAPI()
        cls = MagicMock()
        cls.return_value.__aenter__.return_value = fake
        cls.return_value.__aexit__.return_value = False
        with patch("src.fhl_bible_mcp.tools.strongs.FHLAPIEndpoints", cls):
            await get_word_analysis(book=name, chapter=21, verse=15)
        assert fake.books == [expected], name


@pytest.mark.asyncio
async def test_citation_given_verse_text_points_to_search():
    """把經文內容當出處送進 query_verse_citation：錯誤要說明格式，並指向 search_bible"""
    from src.fhl_bible_mcp.tools.verse import query_verse_citation
    with pytest.raises(InvalidParameterError) as e:
        await query_verse_citation(citation="神愛世人，甚至將他的獨生子賜給他們")

    msg = str(e.value)
    assert "search_bible" in msg
    assert "約 3:16" in msg


@pytest.mark.asyncio
async def test_client_keeps_parse_error_with_raw_response():
    """FHL 版本錯誤時標頭寫 JSON、內容卻是 XML：client 要拋 DataParseError 並保留原始內容，
    不能包成一般錯誤（否則工具無法判斷是版本代碼錯）"""
    import httpx
    from src.fhl_bible_mcp.api import client as client_module
    FHLAPIClient = client_module.FHLAPIClient
    DataParseError = client_module.DataParseError  # client 用絕對匯入，要用同一個類別比對

    xml = "<result><status>Fail:bala not found!</status></result>"
    transport = httpx.MockTransport(lambda req: httpx.Response(
        200, headers={"content-type": "application/json; charset=utf-8"}, text=xml))
    client = FHLAPIClient(base_url="https://bible.fhl.net/api/")
    client._client = httpx.AsyncClient(transport=transport)
    try:
        with pytest.raises(DataParseError) as e:
            await client._make_request("se.php", {"VERSION": "bala", "q": "水"})
    finally:
        await client._client.aclose()
    assert "Fail:bala" in str(e.value.raw_data)
