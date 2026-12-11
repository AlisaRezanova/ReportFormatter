import enum
from datetime import datetime

from sqlalchemy import JSON, CheckConstraint, ForeignKey, Index, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class ReportStatus(str, enum.Enum):
    UPLOADED = "uploaded"
    CHECKED = "checked"
    FIXED = "fixed"
    FAILED = "failed"


class Organization(Base):
    __tablename__ = "organizations"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(unique=True)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("role IN ('user', 'admin')", name="ck_users_role"),
                      CheckConstraint("NOT organization_admin OR organization_id IS NOT NULL", name="ck_membership"))

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(unique=True, index=True)
    organization_id: Mapped[int | None] = mapped_column(ForeignKey("organizations.id"), index=True)
    organization_admin: Mapped[bool] = mapped_column(server_default="false")
    organization: Mapped[Organization | None] = relationship(lazy="selectin")
    password_hash: Mapped[str]
    role: Mapped[str] = mapped_column(default="user", server_default="user")
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    reports: Mapped[list["Report"]] = relationship(back_populates="owner")
    rules: Mapped[list["Rule"]] = relationship(back_populates="owner")


class Folder(Base):
    __tablename__ = "folders"

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("folders.id"), index=True)
    name: Mapped[str]


class MCPToken(Base):
    __tablename__ = "mcp_tokens"

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str]
    token_hash: Mapped[str] = mapped_column(unique=True)
    prefix: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    expires_at: Mapped[datetime]


class Rule(Base):
    __tablename__ = "rules"
    __table_args__ = (Index("uq_publication", "organization_id", "source_rule_id",
                            unique=True, postgresql_where=text("NOT archived")),)

    organization_id: Mapped[int | None] = mapped_column(ForeignKey("organizations.id"), index=True)
    source_rule_id: Mapped[int | None] = mapped_column(ForeignKey("rules.id", ondelete="SET NULL"))
    archived: Mapped[bool] = mapped_column(server_default="false")

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    name: Mapped[str]
    folder_id: Mapped[int | None] = mapped_column(ForeignKey("folders.id"), index=True)
    # NULL keeps the established behavior of manually created/legacy profiles.
    requirements: Mapped[list[dict] | None] = mapped_column(JSON)
    checks: Mapped[dict | None] = mapped_column(JSON)
    source_name: Mapped[str | None]

    margin_left: Mapped[float] = mapped_column(default=3)
    margin_right: Mapped[float] = mapped_column(default=1.5)
    margin_top: Mapped[float] = mapped_column(default=2)
    margin_bottom: Mapped[float] = mapped_column(default=2)

    font_name: Mapped[str] = mapped_column(default="Times New Roman")
    font_size: Mapped[int] = mapped_column(default=12)
    line_spacing: Mapped[float] = mapped_column(default=1.5)
    first_line_indent: Mapped[float] = mapped_column(default=1.25)  # cm

    heading_font_name: Mapped[str] = mapped_column(default="Times New Roman")
    heading_font_size: Mapped[int] = mapped_column(default=12)

    owner: Mapped["User | None"] = relationship(back_populates="rules")


class RuleDraft(Base):
    __tablename__ = "rule_drafts"

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str]
    folder_id: Mapped[int | None] = mapped_column(ForeignKey("folders.id"), index=True)
    source_name: Mapped[str]
    source_kind: Mapped[str]
    requirements: Mapped[list[dict]] = mapped_column(JSON)
    fragments: Mapped[list[dict]] = mapped_column(JSON)
    warnings: Mapped[list[str]] = mapped_column(JSON)
    checks: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Report(Base):
    __tablename__ = "reports"

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    rule_id: Mapped[int] = mapped_column(ForeignKey("rules.id"))
    filename: Mapped[str]
    folder_id: Mapped[int | None] = mapped_column(ForeignKey("folders.id"), index=True)
    formatted_version: Mapped[str | None]
    excluded_fixes: Mapped[list[list] | None] = mapped_column(JSON)
    has_title_page: Mapped[bool | None]
    status: Mapped[ReportStatus] = mapped_column(default=ReportStatus.UPLOADED)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    
    owner: Mapped["User"] = relationship(back_populates="reports")
    rule: Mapped["Rule"] = relationship(lazy="selectin")
    issues: Mapped[list["Issue"]] = relationship(
        back_populates="report", cascade="all, delete-orphan", lazy="selectin"
    )

    @property
    def rule_name(self):
        return self.rule.name

    @property
    def formatted_available(self):
        return self.formatted_version is not None


class Issue(Base):
    __tablename__ = "issues"

    id: Mapped[int] = mapped_column(primary_key=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("reports.id"))
    parameter: Mapped[str]  
    expected: Mapped[str]
    actual: Mapped[str]
    automatic: Mapped[bool] = mapped_column(default=False, server_default="false")
    llm_assisted: Mapped[bool | None]
    location: Mapped[str | None]
    kind: Mapped[str] = mapped_column(default="error", server_default="error")
    related: Mapped[list[dict] | None] = mapped_column(JSON)

    report: Mapped["Report"] = relationship(back_populates="issues")
