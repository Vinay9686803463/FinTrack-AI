from datetime import datetime
from typing import Annotated, Self
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    SecretStr,
    StrictBool,
    model_validator,
)

from app.core.security import validate_password
from app.schemas.user import FullName, UserResponse

Email = Annotated[EmailStr, AfterValidator(str.lower)]
Password = Annotated[SecretStr, Field(min_length=1, max_length=256)]
Token = Annotated[SecretStr, Field(min_length=32, max_length=128)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EmailRequest(Input):
    email: Email


class NewPassword(Input):
    password: Password
    confirm_password: Password

    @model_validator(mode="after")
    def check_password(self) -> Self:
        if self.password != self.confirm_password:
            raise ValueError("Passwords must match")
        validate_password(self.password.get_secret_value())
        return self


class Register(NewPassword, EmailRequest):
    full_name: FullName


class Login(EmailRequest):
    password: Password
    remember_me: StrictBool = False


class Verification(Input):
    token: Token


class ResetPassword(NewPassword, Verification):
    pass


class ConfirmPassword(Input):
    current_password: Password


class ChangePassword(NewPassword, ConfirmPassword):
    pass


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


class SessionInfo(BaseModel):
    session_id: UUID
    session_started_at: datetime
    last_activity_at: datetime
    expires_at: datetime
    current: bool
