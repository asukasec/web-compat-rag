"""Presentation data for a single tab. Versions and references always come from the catalog."""

from pathlib import Path
from typing import Literal

from build import classify
from dialogue import State, verified
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from snapshots import VERSION
from source import BROWSERS

WEB = Path(__file__).resolve().parents[1] / "web"


class Context(BaseModel):
    feature: str | None = Field(None, max_length=512)
    browser: Literal["chrome", "firefox", "safari"] | None = None
    version: str | None = Field(None, max_length=80, pattern=r"^[0-9]+(\.[0-9]+)*$")


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=600)
    state: Context = Field(default_factory=Context)


def support_label(card, browser):
    if browser in card["support"]:
        return card["support"][browser]["version"]
    statement = card["qualified"].get(browser, {}).get("statement")
    kind = classify(statement)
    if kind == "upper_bound":
        return statement["version_added"]
    return {
        "unsupported": "不支持",
        "partial": "部分支持",
        "flag_required": "需开关",
        "supported_start_unknown": "起始未知",
        "unknown": "无数据",
    }.get(kind, "附条件")


def panel(card, ref):
    return {
        "title": card["title"],
        "feature": card["feature"],
        "versions": {b: support_label(card, b) for b in BROWSERS},
        "reference": ref,
    }


def create_site(dialogue, lock):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/assets", StaticFiles(directory=WEB))

    @app.get("/")
    def home():
        return FileResponse(WEB / "index.html")

    @app.get("/api/start")
    def start():
        card = dialogue.catalog.cards["css.selectors.has"]
        ref = verified(card, State(card["feature"], "safari"))["reference"]
        return {"version": VERSION, "example": panel(card, ref)}

    @app.post("/api/ask")
    def ask(turn: Question):
        prior = State(**turn.state.model_dump())
        if prior.feature is not None and prior.feature not in dialogue.catalog.cards:
            raise HTTPException(422, "未知特性，请新建对话。")
        question = turn.question.strip()
        if not question:
            raise HTTPException(422, "请输入问题。")
        with lock:
            reply = dialogue.batch([(question, prior)])[0]
        state = reply["state"]
        detail = None
        if reply["reference"]:
            card = dialogue.catalog.cards[state["feature"]]
            detail = panel(card, reply["reference"])
        return {
            "question": question,
            "answer": reply["answer"],
            "state": state,
            "status": reply["status"],
            "panel": detail,
        }

    return app
