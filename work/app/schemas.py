from pydantic import BaseModel, Field


class User(BaseModel):
    username: str
    email: str | None = Field(default=None)
    password: str


class Token(BaseModel):
    access_token: str
    token_type: str