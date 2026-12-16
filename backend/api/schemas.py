from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt
from typing import Literal
class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")        # unknown fields are errors, not ignored


class MessageIn(_Body):
    text: str = Field(max_length=4000)
    deep_search: StrictBool = False


class RevealIn(_Body):
    path: str = Field(min_length=1, max_length=32767)


class ApproveIn(_Body):
    turn_id: str = Field(min_length=1, max_length=64)
    digest: str = Field(min_length=64, max_length=64)    # a SHA-256 hex digest


class RejectIn(_Body):
    turn_id: str = Field(min_length=1, max_length=64)


class UndoIn(_Body):
    run_id: str | None = None
    revision: str | None = None
    confirm: StrictBool


class RunIn(_Body):
    run_id: str = Field(min_length=1, max_length=200)


class RunUndoIn(RunIn):
    revision: str | None = None
    confirm: StrictBool

class ClearIn(_Body):
    confirm: StrictBool


class SettingIn(_Body):
    key: str = Field(min_length=1, max_length=64)
    value: StrictBool           # a real true/false, never "yes" or 1

class ChooseIn(_Body):
    turn_id: str = Field(min_length=1, max_length=64)
    index: StrictInt = Field(ge=0, le=50)       # a real whole number, never "1" or true


class WorkspaceIn(_Body):
    path: str | None = Field(default=None, max_length=500)

class ClashIn(_Body):
    turn_id: str = Field(min_length=1, max_length=64)
    mode: Literal["replace", "keep_both", "skip", "cancel"]
    items: list[Literal["replace", "keep_both", "skip"]] | None = Field(default=None, max_length=50)

class FeedbackIn(_Body):
    text: str = Field(min_length=1, max_length=1000)
    intent: str = Field(min_length=1, max_length=40)

class CleanupIn(_Body):
    revision: str | None = None
    days: StrictInt = Field(ge=7, le=3650)
    confirm: StrictBool
