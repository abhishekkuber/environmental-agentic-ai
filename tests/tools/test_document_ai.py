"""Tests for src/tools/document_ai.py's Analyzer request (D-132). Offline: a stand-in HTTP session records the request.
TESTS: see the TESTS section of src/tools/document_ai.py.
Exercise content: fictional data.
"""
from __future__ import annotations

import pytest

from src.tools import document_ai as di
from src.tools.contracts import ToolFailure


class Resp:
    def __init__(self, status, body=None, headers=None):
        self.status_code, self._body, self.headers = status, body or {}, headers or {}

    def json(self):
        return self._body


class Session:
    def __init__(self, post_status=202):
        self.posts, self.post_status = [], post_status

    def post(self, url, params=None, **kw):
        self.posts.append((url, params))
        return Resp(self.post_status, headers={"Operation-Location": "https://di.example/op/1"})

    def get(self, url, **kw):
        return Resp(200, {"status": "succeeded", "analyzeResult": {"pages": [{"pageNumber": 1}]}})


@pytest.fixture(autouse=True)
def no_token(monkeypatch):
    monkeypatch.setattr(di._tokens, "header", lambda scope: {"Authorization": "Bearer test"})


def test_layout_without_the_key_value_addon_by_default():
    s = Session()
    out = di.Analyzer("https://di.example", session=s, sleep=lambda _: None).analyze(b"%PDF")
    url, params = s.posts[0]
    assert url.endswith("/prebuilt-layout:analyze") and params == {"api-version": di.DI_API}
    assert out == {"pages": [{"pageNumber": 1}]} and di.KEY_VALUE_ADDON is False


def test_key_values_can_be_asked_for_again():
    s = Session()
    di.Analyzer("https://di.example", session=s, sleep=lambda _: None, key_values=True).analyze(b"%PDF")
    assert s.posts[0][1] == {"api-version": di.DI_API, "features": "keyValuePairs"}


def test_a_busy_reader_is_a_retryable_error():
    with pytest.raises(ToolFailure) as e:
        di.Analyzer("https://di.example", session=Session(post_status=429), sleep=lambda _: None).analyze(b"%PDF")
    assert e.value.error.retryable is True
