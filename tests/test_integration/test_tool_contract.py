"""
工具層契約測試（tool contract tests）

對 tool_contract.json 的每一題，用 MCP server 的 call_tool 直接呼叫工具（會經過
inputSchema 驗證，和模型呼叫時相同），檢查回傳結果裡找得到標準答案。不需要任何 LLM。

這些題目來自一套 114 題的聖經問答 benchmark：每題的呼叫參數取自模型「答對」時實際
使用的呼叫，標準答案用 FHL API 查證過。任何一題失敗，代表「模型就算呼叫對了工具，
也拿不到正確答案」。

會呼叫線上的 FHL API（約 115 次），預設略過；要執行時：
    FHL_LIVE_TESTS=1 pytest tests/test_integration/test_tool_contract.py

expect 規則：
  ["all", [項目, ...]]      回傳內容包含每個項目（項目可以是替代寫法的列表）
  ["count", N]              某個數量欄位（total_count、verse_count…）或某個結果列表的長度等於 N
                            （有 count_keys 時只看那些欄位）
  ["ref", [書卷...], 章, 節] 結果中有一筆的 chapter/verse 等於指定章節
  ["deny"]                  工具回報錯誤、查無或結果為空
  ["tool", [工具名]]        工具呼叫成功（內容沒有唯一答案的題目）
"""
import json
import os
import re
import unicodedata
from pathlib import Path

import pytest
from mcp.types import CallToolRequest, CallToolRequestParams

from fhl_bible_mcp.server import FHLBibleServer

CASES = json.loads((Path(__file__).parent / "tool_contract.json").read_text(encoding="utf-8"))
COUNT_KEYS = {"total_count", "verse_count", "record_count", "count", "total",
              "chapters", "chapter_count", "total_books", "book_count"}

pytestmark = pytest.mark.skipif(
    os.environ.get("FHL_LIVE_TESTS") != "1",
    reason="會呼叫線上 FHL API；設定 FHL_LIVE_TESTS=1 才執行",
)


# ---------- 比對工具 ----------

def norm(s: str) -> str:
    """去除希伯來文／希臘文變音符號、空白與常見標點，轉小寫。"""
    s = "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c))
    return re.sub(r"[\s　*《》「」『』\"'|]", "", s).lower()


def walk(x, key=None):
    yield key, x
    if isinstance(x, dict):
        for k, v in x.items():
            yield from walk(v, k)
    elif isinstance(x, list):
        for v in x:
            yield from walk(v, key)


def parse(text: str):
    """工具回傳可能是純 JSON，或 ```json 區塊後面接說明文字；取第一個 JSON。"""
    m = re.search(r"```(?:json)?\s*(.*?)\s*```", text, re.S)
    t = m.group(1) if m else text.strip()
    try:
        return json.loads(t)
    except ValueError:
        return None


def counts(obj, keys=None):
    out = set()
    for k, v in walk(obj):
        if keys:
            if k in keys and str(v).isdigit():
                out.add(int(v))
        elif isinstance(v, list):
            out.add(len(v))
        elif k in COUNT_KEYS and str(v).isdigit():
            out.add(int(v))
    return out


def has_ref(obj, chapter, verse):
    for _, d in walk(obj):
        if isinstance(d, dict):
            c = d.get("chapter", d.get("chap"))
            v = d.get("verse", d.get("sec"))
            if str(c) == str(chapter) and str(v) == str(verse):
                return True
    return False


def is_empty_or_error(is_error, obj, text):
    if is_error or re.search(r'"status":\s*"(error|not_found)"|錯誤|找不到|查無|not found|不存在', text, re.I):
        return True
    if isinstance(obj, dict):
        if str(obj.get("total_count", "x")) == "0":
            return True
        lists = [v for v in obj.values() if isinstance(v, list)]
        if lists and all(len(v) == 0 for v in lists):
            return True
    return False


def check(rule, is_error, text, obj, count_keys=None):
    kind = rule[0]
    if kind == "all":
        t = norm(text)
        return all(any(norm(alt) in t for alt in (item if isinstance(item, list) else [item]))
                   for item in rule[1])
    if kind == "count":
        return rule[1] in counts(obj, count_keys)
    if kind == "ref":
        return has_ref(obj, rule[2], rule[3])
    if kind == "deny":
        return is_empty_or_error(is_error, obj, text)
    if kind == "tool":
        return not is_error and not re.search(r'"status":\s*"error"', text)
    raise ValueError(f"unknown rule {kind}")


# ---------- 測試 ----------

@pytest.fixture
def call_tool():
    # 每個測試建立新的 server：pytest-asyncio 每個測試用新的 event loop，
    # 共用的 server 裡的 HTTP client 會綁在已關閉的 loop 上（"Event loop is closed"）
    server = FHLBibleServer()
    handler = server.server.request_handlers[CallToolRequest]

    async def _call(name, arguments):
        req = CallToolRequest(method="tools/call", params=CallToolRequestParams(name=name, arguments=arguments))
        res = (await handler(req)).root
        text = "\n".join(getattr(c, "text", "") for c in res.content)
        return bool(res.isError), text

    return _call


def _param(case):
    marks = ([pytest.mark.xfail(reason=case["xfail"], strict=case.get("xfail_strict", True))]
             if case.get("xfail") else [])
    return pytest.param(case, id=case["id"], marks=marks)


@pytest.mark.asyncio
@pytest.mark.parametrize("case", [_param(c) for c in CASES])
async def test_tool_returns_gold_answer(case, call_tool):
    calls = [case["call"], *case.get("extra_calls", [])]
    results = [await call_tool(name, args) for name, args in calls]
    is_error = any(err for err, _ in results)
    text = "\n".join(t for _, t in results)
    objs = [parse(t) for _, t in results]
    obj = objs[0] if len(objs) == 1 else objs

    failed = [r for r in case["expect"] if not check(r, is_error, text, obj, case.get("count_keys"))]
    assert not failed, (
        f"{case['id']}「{case['question']}」\n呼叫 {calls}\n未通過 {failed}\n回傳前 500 字：{text[:500]}"
    )
