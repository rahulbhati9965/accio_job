from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, EmailStr, Field

PredictionBucket = Literal["0-5", "6-10", "11+"]
ExtraType = Literal["wide", "no_ball", "bye", "leg_bye"]
WicketType = Literal["bowled", "caught", "lbw", "run_out", "stumped", "hit_wicket"]


class SignupRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6, max_length=128)
    name: str = Field(min_length=1, max_length=80)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class PredictionRequest(BaseModel):
    innings: int = Field(ge=1, le=2)
    over: int = Field(ge=1, le=50)
    bucket: PredictionBucket


class ChatRequest(BaseModel):
    text: str = Field(min_length=1, max_length=280)


class AskRequest(BaseModel):
    question: str = Field(min_length=2, max_length=300)


class CustomBallSpec(BaseModel):
    runsBatter: int = Field(default=0, ge=0, le=6)
    extrasRuns: int = Field(default=0, ge=0, le=5)
    extraType: ExtraType | None = None
    isWicket: bool = False
    wicketType: WicketType | None = None


class SimulateRequest(BaseModel):
    action: Literal["ball", "pause", "resume", "reset"] = "ball"
    count: int = Field(default=1, ge=1, le=30)
    ball: CustomBallSpec | None = None


class PushSubscriptionKeys(BaseModel):
    p256dh: str
    auth: str


class PushSubscribeRequest(BaseModel):
    matchId: str = "demo"
    endpoint: str
    keys: PushSubscriptionKeys
