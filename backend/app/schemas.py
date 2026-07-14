"""Pydantic response models for the API."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel


class Layer(BaseModel):
    name: str
    analyzer: str | None = None
    png_path: str | None = None
    geotiff_path: str | None = None
    legend: dict[str, Any]
    stats: dict[str, Any] = {}


class Skip(BaseModel):
    analyzer: str
    skipped_because: str


class Finding(BaseModel):
    severity: Literal["info", "notable", "alert"]
    domain_tags: list[str]
    text: str
    numbers: dict[str, Any] = {}


class AnalyzeResponse(BaseModel):
    id: str
    profile: dict[str, Any]
    layers: list[Layer]
    skips: list[Skip]
    findings: list[Finding] = []
    report_markdown: str | None = None
    narration_source: str | None = None
