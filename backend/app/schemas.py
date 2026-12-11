from datetime import datetime

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints, field_validator

from app.models import ReportStatus
from app.domains.rules.profile import CheckOptions, Requirement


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
    model_config = ConfigDict(extra='forbid')
    email: Email
    password: NewPassword


class UserUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    email: Email | None = None
    password: NewPassword | None = None
    current_password: SecretStr


class OrganizationRead(ORMModel):
    id: int
    name: str


class UserRead(ORMModel):
    organization: OrganizationRead | None
    organization_admin: bool
    id: int
    email: str
    role: str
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
    checks: CheckOptions | None = None
    folder_id: int | None = None


class RuleRead(RuleBase, ORMModel):
    organization_id: int | None
    id: int
    owner_id: int | None
    requirements: list[Requirement] | None = None
    checks: CheckOptions | None = None
    source_name: str | None = None
    folder_id: int | None = None


class DraftRead(ORMModel):
    id: int
    name: str
    source_name: str
    source_kind: str
    requirements: list[Requirement]
    warnings: list[str]
    checks: CheckOptions
    created_at: datetime
    folder_id: int | None = None


FolderName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100, pattern=r'^[^/\\\r\n\x00]+$')]


class FolderCreate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: FolderName
    parent_id: int | None = None


class FolderUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: FolderName | None = None
    parent_id: int | None = None


class FolderRead(ORMModel):
    id: int
    name: str
    parent_id: int | None


class FolderAssignment(BaseModel):
    model_config = ConfigDict(extra='forbid')
    folder_id: int | None


class MCPTokenCreate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class MCPTokenRead(ORMModel):
    id: int
    name: str
    prefix: str
    created_at: datetime
    expires_at: datetime


class MCPTokenCreated(MCPTokenRead):
    token: str


class ReportUpdate(BaseModel):
    filename: Annotated[str, StringConstraints(strip_whitespace=True, min_length=6)] | None = None
    has_title_page: bool | None = None
    folder_id: int | None = None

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
    location: str | None = None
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
    kind: str = "error"
    related: list[dict] | None = None


class ReportRead(ORMModel):
    rule_name: str
    id: int
    filename: str
    has_title_page: bool | None
    status: ReportStatus
    rule_id: int
    created_at: datetime
    folder_id: int | None = None
    formatted_available: bool = False
    issues: list[IssueRead] = Field(default_factory=list)
