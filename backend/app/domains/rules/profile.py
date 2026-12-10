"""Validated profile contract shared by extraction, review and the checker."""

import math
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


SCOPES = {"page", "body", "heading_1", "heading_2", "heading_3"}
PARAMETERS = {
    "margin_left": ("cm", 0, 10), "margin_right": ("cm", 0, 10),
    "margin_top": ("cm", 0, 10), "margin_bottom": ("cm", 0, 10),
    "font_name": ("", None, None), "font_size": ("pt", 1, 200),
    "bold": ("", None, None), "italic": ("", None, None),
    "alignment": ("", None, None), "first_line_indent": ("cm", -10, 10),
    "line_spacing": ("multiple", 0.1, 10),
    "space_before": ("pt", 0, 300), "space_after": ("pt", 0, 300),
}


class SourceReference(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fragment_id: str = Field(min_length=1, max_length=100)
    location: str = Field(min_length=1, max_length=200)
    quote: str = Field(min_length=1, max_length=6000)


class Requirement(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=100)
    scope: str = Field(min_length=1, max_length=100)
    parameter: str = Field(min_length=1, max_length=100)
    value: str | float | bool | None = None
    unit: str = Field(default="", max_length=40)
    modality: Literal["mandatory", "recommendation", "example", "observation", "uncertain"] = "uncertain"
    decision: Literal["pending", "accept", "reject"] = "pending"
    sources: list[SourceReference] = Field(default_factory=list, max_length=500)
    note: str = Field(default="", max_length=3000)


def supported(item: Requirement | dict) -> bool:
    scope = item.scope if isinstance(item, Requirement) else item["scope"]
    parameter = item.parameter if isinstance(item, Requirement) else item["parameter"]
    return scope in SCOPES and parameter in PARAMETERS and (
        (scope == "page") == parameter.startswith("margin_")
    )


def value_problem(item: Requirement) -> str | None:
    if not supported(item):
        return None
    value, parameter = item.value, item.parameter
    unit, low, high = PARAMETERS[parameter]
    if parameter == "font_name":
        if not isinstance(value, str) or not value.strip() or len(value) > 100:
            return "Укажите название шрифта"
    elif parameter in {"bold", "italic"}:
        if type(value) is not bool:
            return "Начертание должно иметь значение Да или Нет"
    elif parameter == "alignment":
        if value not in {"left", "right", "center", "both"}:
            return "Выберите поддерживаемое выравнивание"
    else:
        if parameter == "line_spacing" and item.unit == "pt":
            unit, low, high = "pt", 1, 300
        if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
            return f"Недопустимое значение {parameter}, допустимо от {low} до {high}"
    if item.unit != unit:
        return f"Для {parameter} нужна единица {unit or 'без единицы'}"
    return None


class CheckOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    toc: bool = True
    bibliography: bool = True
    unused_sources: bool = False
    formulas: bool = True
    objects: bool = True
    figure_numbering: Literal["continuous", "section", "unspecified"] = "unspecified"
    table_numbering: Literal["continuous", "section", "unspecified"] = "unspecified"
    formula_numbering: Literal["continuous", "section", "unspecified"] = "unspecified"


class ProfileReview(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    requirements: list[Requirement] = Field(max_length=1000)
    checks: CheckOptions = Field(default_factory=CheckOptions)

    @model_validator(mode="after")
    def unique_ids(self):
        if not self.name.strip():
            raise ValueError("Укажите название профиля")
        if len({item.id for item in self.requirements}) != len(self.requirements):
            raise ValueError("Повторяющийся идентификатор требования")
        return self


def validate_confirmation(items: list[Requirement]):
    chosen = {}
    for item in items:
        if item.decision == "pending":
            raise ValueError("Примите или исключите каждое требование")
        if item.decision != "accept":
            continue
        problem = value_problem(item)
        if problem:
            raise ValueError(problem)
        if supported(item):
            key = (item.scope, item.parameter)
            value = (item.value, item.unit)
            if key in chosen and chosen[key] != value:
                raise ValueError(f"Разрешите конфликт: {item.scope}, {item.parameter}")
            chosen[key] = value
    if not chosen:
        raise ValueError("Примите хотя бы одно поддерживаемое правило")


def active_requirements(rule):
    return [item for item in (rule.requirements or [])
            if item["decision"] == "accept" and supported(item)]
