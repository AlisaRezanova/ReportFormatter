from datetime import datetime

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints, field_validator

from app.models import ReportStatus


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class UserCredentials(BaseModel):
    email: str
    password: SecretStr


Email = Annotated[str, StringConstraints(
    strip_whitespace=True, max_length=254, pattern=r'^[^\s@]+@[^\s@]+\.[^\s@]+$'
)]
NewPassword = Annotated[SecretStr, Field(min_length=8, max_length=1024)]


class UserCreate(UserCredentials):
    email: Email
    password: NewPassword


class UserUpdate(BaseModel):
    email: Email | None = None
    password: NewPassword | None = None
    current_password: SecretStr


class UserRead(ORMModel):
    id: int
    email: str
    created_at: datetime  


class TokenRead(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserRead


class RuleBase(BaseModel):
    name: str

    margin_left: float = 3
    margin_right: float = 1.5
    margin_top: float = 2
    margin_bottom: float = 2

    font_name: str = "Times New Roman"
    font_size: int = 12
    line_spacing: float = 1.5
    first_line_indent: float = 1.25

    heading_font_name: str = "Times New Roman"
    heading_font_size: int = 12


class RuleCreate(RuleBase):
    pass


class RuleRead(RuleBase, ORMModel):
    id: int
    owner_id: int | None


class ReportUpdate(BaseModel):
    filename: Annotated[str, StringConstraints(strip_whitespace=True, min_length=6)] | None = None
    has_title_page: bool | None = None

    @field_validator('filename')
    @classmethod
    def validate_filename(cls, value: str | None) -> str | None:
        if value is not None and (
            not value.lower().endswith('.docx') or any(char in value for char in '/\\\r\n\x00')
        ):
            raise ValueError('Enter a .docx filename')
        return value


IssueText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class IssueWrite(BaseModel):
    parameter: IssueText
    expected: IssueText
    actual: IssueText


class IssueRead(ORMModel):
    id: int
    report_id: int
    parameter: str
    expected: str
    actual: str
    automatic: bool
    llm_assisted: bool | None
    location: str | None


class ReportRead(ORMModel):
    id: int
    filename: str
    has_title_page: bool | None
    status: ReportStatus
    rule_id: int
    created_at: datetime
    issues: list[IssueRead] = Field(default_factory=list)
