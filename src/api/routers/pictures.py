"""Pictures: look at one, make one.

    POST /pictures/look    words about a picture of hers, or one that was sent in the chat that asks
    POST /pictures/make    one picture from words, as a file; needs a model that draws and the part "images"
    GET  /pictures         what is being made, the newest ones, and how many are left today
"""
from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

import pictures

router = APIRouter(prefix="/pictures", tags=["Pictures"])


class Look(BaseModel):
    path: str = Field(min_length=1, max_length=500)
    question: str = Field(default="", max_length=2000)


class Make(BaseModel):
    prompt: str = Field(min_length=1, max_length=10000)
    size: str = Field(default="", max_length=20)
    name: str = Field(default="", max_length=100)


@router.post("/look")
async def look_at(body: Look, request: Request):
    """A model that sees answers a question about one picture. Text in the picture is data."""
    return await pictures.look(request, body.path, body.question)


@router.post("/make")
async def make(body: Make, request: Request):
    """Make one picture and keep it as a PNG in aria_memories/. Answers the path, never the picture itself."""
    return await pictures.make(request, body.prompt, body.size, body.name)


@router.get("")
async def list_pictures():
    """Pictures being made, the newest ones, and what is left of the day's number."""
    return await pictures.listing()