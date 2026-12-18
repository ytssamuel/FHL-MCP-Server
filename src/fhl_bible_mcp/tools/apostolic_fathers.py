"""
Apostolic Fathers (使徒教父) Tools for MCP Server

Provides tools for querying and searching Apostolic Fathers books (201-217).
"""

import logging
from typing import Any

from fhl_bible_mcp.api.endpoints import FHLAPIEndpoints
from fhl_bible_mcp.utils.booknames import deutero_book_table

logger = logging.getLogger(__name__)

# Apostolic Fathers book mapping (Book ID 201-217)
# 單一來源：utils/booknames.py 的 BIBLE_BOOKS 與 DEUTERO_ALIASES（依 FHL 實際編號）
APOSTOLIC_FATHERS_BOOKS = deutero_book_table(201, 217)


def get_apostolic_fathers_tool_definitions() -> list[dict[str, Any]]:
    """
    Get MCP tool definitions for Apostolic Fathers operations.
    
    Returns:
        List of tool definitions
    """
    return [
        {
            "name": "get_apostolic_fathers_verse",
            "description": (
                "查詢使徒教父 (Apostolic Fathers) 文獻內容（黃錫木主編版），共 17 卷，編號 201-217：\n"
                "201 革利免前書、202 革利免後書、203-209 伊格那丟的七封書信（致以弗所、馬內夏、他拉勒、羅馬、"
                "非拉鐵非、士每拿人書，及致坡旅甲書）、210 坡旅甲致腓立比人書、211 坡旅甲殉道記、"
                "212 十二使徒遺訓、213 巴拿巴書信、214 黑馬牧人書、215 致丟格那妥書、216 帕皮亞殘篇、217 眾長老的傳統。"
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "book": {
                        "type": "string",
                        "description": (
                            "使徒教父書卷：編號（201-217）、中文名（如 '十二使徒遺訓'、'伊格那丟致羅馬人書'）"
                            "或英文名（如 'Didache'、'1 Clement'）。"
                        ),
                    },
                    "chapter": {
                        "type": "integer",
                        "description": "章數",
                    },
                    "verse": {
                        "type": "string",
                        "description": (
                            "節數（可選）。支援多種格式：\n"
                            "- 單節：'1'\n"
                            "- 範圍：'1-5'\n"
                            "- 多節：'1,3,5'\n"
                            "- 混合：'1-2,5,8-10'\n"
                            "若不提供則返回整章"
                        ),
                    },
                },
                "required": ["book", "chapter"],
            },
        },
        {
            "name": "search_apostolic_fathers",
            "description": (
                "在使徒教父 (Apostolic Fathers) 文獻中搜尋關鍵字。搜尋範圍為書卷 201-217。"
                "使用黃錫木主編《使徒教父著作》版本。"
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "搜尋關鍵字",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "返回結果數量上限",
                    },
                    "offset": {
                        "type": "integer",
                        "description": "跳過的結果數量（用於分頁）",
                    },
                },
                "required": ["query"],
            },
        },
        {
            "name": "list_apostolic_fathers_books",
            "description": "列出所有可用的使徒教父書卷及其資訊",
            "inputSchema": {
                "type": "object",
                "properties": {},
            },
        },
    ]


async def handle_get_apostolic_fathers_verse(
    api_client: FHLAPIEndpoints, arguments: dict[str, Any]
) -> list[dict[str, Any]]:
    """
    Handle get_apostolic_fathers_verse tool call.
    
    Args:
        api_client: FHL API client
        arguments: Tool arguments
        
    Returns:
        List of MCP response messages
    """
    try:
        book = arguments["book"]
        chapter = arguments["chapter"]
        verse = arguments.get("verse")
        
        # Get book info for display name
        book_info = APOSTOLIC_FATHERS_BOOKS.get(book)
        display_name = book_info["name_zh"] if book_info else book
        
        result = await api_client.get_apostolic_fathers_verse(
            book=book,
            chapter=chapter,
            verse=verse,
        )
        
        if result.get("status") == "success":
            record_count = result.get("record_count", 0)
            v_name = result.get("v_name", "黃錫木主編《使徒教父著作》")
            v_code = result.get("version", "afhuang")
            
            # Get bid from first record (if available)
            records = result.get("record", [])
            bid = records[0].get("bid", "未知") if records else "未知"
            
            # Format verses with proper book name
            verses = []
            for verse_obj in records:
                verses.append({
                    "book": display_name,
                    "book_id": verse_obj.get("bid", bid),
                    "chapter": chapter,
                    "verse": verse_obj.get("sec", ""),
                    "text": verse_obj.get("bible_text", "")
                })
            
            # Return structured JSON format
            response_data = {
                "status": "success",
                "query_type": "apostolic_fathers_verse",
                "book": display_name,
                "book_id": bid,
                "chapter": chapter,
                "verse": verse,
                "version": {
                    "code": v_code,
                    "name": v_name
                },
                "verse_count": record_count,
                "verses": verses
            }
            
            import json
            response = f"```json\n{json.dumps(response_data, ensure_ascii=False, indent=2)}\n```"
            
            return [{"type": "text", "text": response}]
        else:
            error_msg = result.get("error", "未知錯誤")
            return [{"type": "text", "text": f"❌ 查詢失敗: {error_msg}"}]
            
    except Exception as e:
        logger.error(f"Error in get_apostolic_fathers_verse: {e}", exc_info=True)
        return [{"type": "text", "text": f"❌ 錯誤: {str(e)}"}]


async def handle_search_apostolic_fathers(
    api_client: FHLAPIEndpoints, arguments: dict[str, Any]
) -> list[dict[str, Any]]:
    """
    Handle search_apostolic_fathers tool call.
    
    Args:
        api_client: FHL API client
        arguments: Tool arguments
        
    Returns:
        List of MCP response messages
    """
    try:
        query = arguments["query"]
        limit = arguments.get("limit")
        offset = arguments.get("offset", 0)
        
        # Create reverse lookup: bid -> book name
        bid_to_name = {}
        for book_key, book_info in APOSTOLIC_FATHERS_BOOKS.items():
            bid = book_info["id"]
            if bid not in bid_to_name:
                bid_to_name[bid] = book_info["name_zh"]
        
        result = await api_client.search_apostolic_fathers(
            query=query,
            limit=limit,
            offset=offset,
        )
        
        if result.get("status") == "success":
            returned = len(result.get("record", []))
            # FHL 的 record_count 會被 limit / offset 截斷；第一頁沒填滿時就是總數，否則另外查真實總數
            if offset == 0 and (limit is None or returned < limit):
                record_count = returned
            else:
                counted = await api_client.search_apostolic_fathers(query=query, count_only=True)
                record_count = int(counted.get("record_count", returned))
            key = result.get("key", query)
            
            # Format search results with proper book names
            results = []
            for verse_obj in result.get("record", []):
                bid = verse_obj.get("bid", "")
                chap = verse_obj.get("chap", "")
                sec = verse_obj.get("sec", "")
                text = verse_obj.get("bible_text", "")
                
                # Use our book name mapping instead of API's chineses
                book_name = bid_to_name.get(int(bid), verse_obj.get("chineses", ""))
                
                results.append({
                    "book": book_name,
                    "book_id": bid,
                    "chapter": chap,
                    "verse": sec,
                    "text": text
                })
            
            # Return structured JSON format
            response_data = {
                "status": "success",
                "query_type": "apostolic_fathers_search",
                "keyword": key,
                "total_count": record_count,
                "returned_count": len(results),
                "offset": offset,
                "results": results
            }
            
            import json
            response = f"```json\n{json.dumps(response_data, ensure_ascii=False, indent=2)}\n```"
            
            return [{"type": "text", "text": response}]
        else:
            error_msg = result.get("error", "未知錯誤")
            return [{"type": "text", "text": f"❌ 搜尋失敗: {error_msg}"}]
            
    except Exception as e:
        logger.error(f"Error in search_apostolic_fathers: {e}", exc_info=True)
        return [{"type": "text", "text": f"❌ 錯誤: {str(e)}"}]


async def handle_list_apostolic_fathers_books(
    api_client: FHLAPIEndpoints, arguments: dict[str, Any]
) -> list[dict[str, Any]]:
    """
    Handle list_apostolic_fathers_books tool call.
    
    Args:
        api_client: FHL API client (unused)
        arguments: Tool arguments (unused)
        
    Returns:
        List of MCP response messages
    """
    try:
        # Group by book ID
        books_by_id: dict[int, dict[str, Any]] = {}
        for abbr, info in APOSTOLIC_FATHERS_BOOKS.items():
            book_id = info["id"]
            if book_id not in books_by_id:
                books_by_id[book_id] = info.copy()
                books_by_id[book_id]["abbrs"] = []
            books_by_id[book_id]["abbrs"].append(abbr)
        
        # Build books list
        books_list = []
        for book_id in sorted(books_by_id.keys()):
            info = books_by_id[book_id]
            books_list.append({
                "id": book_id,
                "name_zh": info["name_zh"],
                "name_en": info["name_en"],
                "abbreviations": info["abbrs"]
            })
        
        # Return structured JSON format
        response_data = {
            "status": "success",
            "query_type": "list_apostolic_fathers_books",
            "id_range": "201-217",
            "book_count": len(books_list),
            "books": books_list
        }
        
        import json
        response = f"```json\n{json.dumps(response_data, ensure_ascii=False, indent=2)}\n```"
        return [{"type": "text", "text": response}]
        
    except Exception as e:
        logger.error(f"Error in list_apostolic_fathers_books: {e}", exc_info=True)
        return [{"type": "text", "text": f"❌ 錯誤: {str(e)}"}]
