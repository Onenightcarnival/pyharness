"""What travels with a user's message: the one grammar of its attachments."""

from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage

from pyxis_harness_agent import serialize_message
from pyxis_harness_sessions import attachments


def test_an_attachment_is_written_and_read_back():
    plain = attachments.block(
        "file", {"path": "/a b&c.md", "truncated": False, "note": None}, "one\n\n</attached-file> two"
    )
    binary = attachments.block("file", {"path": "/x.png", "binary": True, "bytes": 12})
    spot = attachments.block("selection", {"path": "/r.html", "element": 'main > h1[data-x="1"]'}, "<h1>Q2</h1>")
    other = attachments.block("kind-of-its-own", {"path": "/n"}, "x")  # a kind nobody listed
    assert plain == '<attached-file path="/a b&amp;c.md">\none\n\n<\\/attached-file> two\n</attached-file>'
    assert binary == '<attached-file path="/x.png" binary="true" bytes="12"></attached-file>'
    assert spot.startswith('<attached-selection path="/r.html" element="main &gt; h1[data-x=&quot;1&quot;]">\n')
    content = attachments.append("typed  \n", [plain, binary, spot, other])
    assert content.startswith("typed\n\n<attached-file") and attachments.append("typed", []) == "typed"
    typed, found = attachments.describe(content)
    assert typed == attachments.strip(content) == "typed"
    assert found == [
        {"path": "/a b&c.md", "kind": "file", "preview": "one </attached-file> two", "rows": 2},
        {"path": "/x.png", "binary": "true", "bytes": "12", "kind": "file", "preview": "", "rows": 0},
        {
            "path": "/r.html",
            "element": 'main > h1[data-x="1"]',
            "kind": "selection",
            "preview": "<h1>Q2</h1>",
            "rows": 1,
        },
        {"path": "/n", "kind": "kind-of-its-own", "preview": "x", "rows": 1},
    ]
    assert attachments.describe("no attachments <attached-file> left open") == (
        "no attachments <attached-file> left open",
        [],
    )
    assert attachments.strip("") == "" and attachments.describe(None) == ("", [])


def test_a_user_message_is_served_with_its_typed_text_and_attachments():
    content = attachments.append("look", [attachments.block("file", {"path": "/a.md"}, "body")])
    served = serialize_message(HumanMessage(content=content, id="1"))
    assert served["content"] == content and served["text"] == "look"
    assert served["attachments"] == [{"path": "/a.md", "kind": "file", "preview": "body", "rows": 1}]
    assert serialize_message(HumanMessage(content="plain", id="2"))["attachments"] == []
    assert "attachments" not in serialize_message(AIMessage(content=content, id="3"))
