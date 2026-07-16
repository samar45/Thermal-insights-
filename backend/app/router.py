"""Capability router: run every analyzer whose REQUIRES is satisfied, record skips."""
from __future__ import annotations

import importlib
import logging
from pathlib import Path
from typing import Any

import numpy as np

log = logging.getLogger(__name__)

# Analyzer modules are registered by name; each must expose REQUIRES and analyze().
# Focused POC: three proven, physically-defined products only.
# (cluster / anomaly / water / burn analyzers stay in the tree but are not run —
# they produced noisy or unlabelled output on arbitrary imagery.)
ANALYZER_MODULES = ["indices", "thermal", "change"]


def _unmet(requires: dict, profile: dict) -> str | None:
    """Reason the profile fails REQUIRES, or None when satisfied."""
    missing = [b for b in requires.get("bands", []) if b not in profile["bands"]]
    if missing:
        return f"missing bands: {', '.join(missing)}"
    if requires.get("pair") and not profile.get("is_pair"):
        return "requires a before/after image pair"
    max_res = requires.get("max_resolution_m")
    if max_res and (profile.get("resolution_m") or 0) > max_res:
        return (f"resolution {profile.get('resolution_m')} m coarser than "
                f"required {max_res} m")
    return None


def run_all(stack: np.ndarray, profile: dict, out_dir: Path
            ) -> tuple[list[dict], list[dict], dict[str, Any]]:
    """Returns (layers, skips, findings_inputs keyed by analyzer name)."""
    layers: list[dict] = []
    skips: list[dict] = []
    findings_inputs: dict[str, Any] = {}
    profile["out_dir"] = out_dir  # analyzers write artifacts here (contract keeps
    # the analyze(stack, profile) signature, so out_dir travels in the profile)

    for name in ANALYZER_MODULES:
        try:
            mod = importlib.import_module(f"app.analyzers.{name}")
        except ModuleNotFoundError:
            skips.append({"analyzer": name, "skipped_because": "not implemented yet"})
            continue

        reason = _unmet(mod.REQUIRES, profile)
        if reason:
            skips.append({"analyzer": name, "skipped_because": reason})
            continue

        try:
            result = mod.analyze(stack, profile)
        except ValueError as exc:  # analyzers self-skip with a clean reason
            log.info("analyzer %s skipped itself: %s", name, exc)
            skips.append({"analyzer": name, "skipped_because": str(exc)})
            continue
        except Exception as exc:  # analyzer crash must not sink the whole run
            log.exception("analyzer %s failed", name)
            skips.append({"analyzer": name, "skipped_because": f"failed: {exc}"})
            continue

        for layer in result["layers"]:
            layer["analyzer"] = name
        layers.extend(result["layers"])
        findings_inputs[name] = {"stats": result["stats"],
                                 **result.get("findings_input", {})}

    return layers, skips, findings_inputs
