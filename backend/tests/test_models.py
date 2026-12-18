"""Picking a model per call: only from the server's fixed list, and only with a key (else the free keyword brain)."""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.adapters import KEYWORD, MODEL_CHOICES, brain_for, model_menu
from app.main import app
from app.rescue.brains import KeywordBrain, LLMBrain

DEEPSEEK = "deepseek/deepseek-v4.1-flash-1214"
keyword = KeywordBrain()


def llm(configured: bool):
    settings = SimpleNamespace(rescue_model=DEEPSEEK, rescue_reasoning="off")
    return SimpleNamespace(configured=configured, settings=settings)


def test_no_pick_keeps_the_servers_brain():
    assert brain_for(None, keyword, llm(True)) is keyword


def test_a_listed_model_gets_its_own_brain():
    b = brain_for("anthropic/claude-haiku-5.5", keyword, llm(True))
    assert isinstance(b, LLMBrain) and b.name == "anthropic/claude-haiku-5.5"


def test_keyword_is_always_allowed_and_free():
    assert brain_for(KEYWORD, LLMBrain(llm(True)), llm(True)).simulated is True


def test_an_unlisted_model_is_refused():
    with pytest.raises(ValueError, match="not on this server's list"):
        brain_for("openai/gpt-6.2-sol-pro", keyword, llm(True))  # $2 / $10: not on the list


def test_without_a_key_only_keyword_is_offered():
    assert [m["id"] for m in model_menu(keyword, llm(False))["models"]] == [KEYWORD]
    with pytest.raises(ValueError, match="no API key"):
        brain_for(DEEPSEEK, keyword, llm(False))


def test_with_a_key_the_whole_list_is_offered():
    menu = model_menu(LLMBrain(llm(True)), llm(True))
    assert [m["id"] for m in menu["models"]] == [KEYWORD, *MODEL_CHOICES] and menu["default"] == DEEPSEEK


def test_the_text_call_refuses_an_unlisted_model():
    with TestClient(app) as c, c.websocket_connect("/ws/rescue") as ws:
        ws.send_json({"type": "start", "awb": "AWB1001", "case": "failed_delivery", "model": "x/expensive"})
        assert "not on this server's list" in ws.receive_json()["message"]


def test_the_brain_endpoint_lists_models():
    with TestClient(app) as c:
        b = c.get("/api/rescue/brain").json()
    assert b["models"][0]["id"] == KEYWORD and b["default"] == KEYWORD  # tests run without a key
