"""Report narration: offline template (default) + optional Claude API path.

The template narrator always works — no network, no key, no cost — and is the
demo path. If ANTHROPIC_API_KEY is set, the LLM path (claude-sonnet-4-6,
temperature 0) rephrases the report; any failure falls back to the template.
The narrator may rephrase finding text but never invents numbers: the LLM is
given only the findings/stats JSON and instructed to quote values verbatim.
"""
from __future__ import annotations

import logging
import os
from datetime import date
from typing import Any

log = logging.getLogger(__name__)

SEVERITY_HEADINGS = [("alert", "Alerts"), ("notable", "Notable observations"),
                     ("info", "Context")]
NARRATION_MODEL = "claude-sonnet-4-6"


def narrate(profile: dict[str, Any], findings: list[dict], layers: list[dict],
            skips: list[dict], lens: str | None = None) -> tuple[str, str]:
    """Returns (report_markdown, source). source: "claude" | "template"."""
    template = build_template_report(profile, findings, layers, skips, lens)
    if os.environ.get("ANTHROPIC_API_KEY"):
        try:
            return _narrate_llm(template, lens), "claude"
        except Exception:
            log.exception("LLM narration failed; using template fallback")
    return template, "template"


def build_template_report(profile: dict[str, Any], findings: list[dict],
                          layers: list[dict], skips: list[dict],
                          lens: str | None) -> str:
    lines: list[str] = ["# Satellite image analysis report", ""]
    lines.append(f"*Generated {date.today().isoformat()}"
                 + (f" — {lens} lens*" if lens else "*"))
    lines.append("")

    lines.append("## Scene")
    scene: list[str] = []
    if profile.get("is_pair"):
        scene.append("before/after image pair")
    size = f"{profile.get('width')} × {profile.get('height')} px"
    if profile.get("resolution_m"):
        size += f" at {profile['resolution_m']} m/px"
    scene.append(size)
    if profile.get("crs"):
        scene.append(f"georeferenced ({profile['crs']})")
    else:
        scene.append("no georeference (plain image)")
    bands = ", ".join(profile.get("bands", {}).keys()) or "none identified"
    scene.append(f"bands: {bands}")
    if profile.get("cloud_pct") is not None:
        scene.append(f"cloud/shadow cover {profile['cloud_pct']}%")
    scene_text = "; ".join(scene)
    lines.append(scene_text[0].upper() + scene_text[1:] + ".")
    lines.append("")

    lines.append("## Findings")
    if not findings:
        lines.append("No rule thresholds were crossed; the scene shows no "
                     "flagged conditions.")
    for sev, heading in SEVERITY_HEADINGS:
        group = [f for f in findings if f["severity"] == sev]
        if not group:
            continue
        lines.append(f"### {heading}")
        for f in group:
            tags = ", ".join(f["domain_tags"])
            lines.append(f"- {f['text']} *({tags})*")
        lines.append("")

    lines.append("## Analyses performed")
    for layer in layers:
        stats = layer.get("stats") or {}
        parts = []
        for key in ("mean", "changed_pct", "hotspot_pct", "anomaly_pct"):
            if isinstance(stats.get(key), (int, float)):
                parts.append(f"{key.replace('_', ' ')} {stats[key]}")
        if "classes" in stats:
            top = max(stats["classes"], key=stats["classes"].get)
            parts.append(f"dominant class: {top} ({stats['classes'][top]}%)")
        suffix = f" — {'; '.join(parts)}" if parts else ""
        lines.append(f"- **{layer['name']}**{suffix}")
    lines.append("")

    if skips:
        lines.append("## Skipped analyses")
        lines.append("These analyses were not applicable to this upload:")
        for s in skips:
            lines.append(f"- **{s['analyzer']}** — {s['skipped_because']}")
        lines.append("")

    lines.append("---")
    lines.append("*Automated report. Statistics are computed on valid "
                 "(cloud- and nodata-free) pixels only.*")
    return "\n".join(lines)


def _narrate_llm(template_report: str, lens: str | None) -> str:
    """Rephrase the template report via the Claude API (claude-sonnet-4-6).

    Dormant unless ANTHROPIC_API_KEY is set; callers fall back on exception.
    """
    import anthropic

    client = anthropic.Anthropic(max_retries=1, timeout=30.0)
    lens_line = (f"Emphasise implications for the {lens} domain." if lens
                 else "Keep the emphasis neutral across domains.")
    response = client.messages.create(
        model=NARRATION_MODEL,
        max_tokens=1500,
        temperature=0,
        system=(
            "You rewrite an automated satellite-analysis report into fluent "
            "plain language for a non-expert reader. STRICT RULE: never invent, "
            "round, or alter any number — quote every figure exactly as given; "
            "if a value is not in the input, do not mention it. Keep the "
            "markdown section structure. " + lens_line
        ),
        messages=[{"role": "user", "content": template_report}],
    )
    text = "".join(block.text for block in response.content
                   if block.type == "text")
    if not text.strip():
        raise ValueError("empty narration from model")
    return text
