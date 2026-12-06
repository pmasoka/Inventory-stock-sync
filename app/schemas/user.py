from datetime import datetime

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field
)


class UserRegister(BaseModel):

    username: str = Field(
        min_length=3,
        max_length=50,
        pattern=r"^[a-zA-Z0-9_.-]+$"
    )

    email: EmailStr

    password: str = Field(
        min_length=8,
        max_length=128
    )


class UserLogin(BaseModel):

    email: EmailStr

    password: str = Field(
        min_length=1,
        max_length=128
    )


class UserResponse(BaseModel):

    id: int

    username: str

    email: EmailStr

    is_active: bool

    created_at: datetime

    model_config = ConfigDict(
        from_attributes=True
    )