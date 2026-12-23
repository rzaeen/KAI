"""Compatibility re-exports for the read-only skill tools.

The tool implementations live in ``kai_tools.builtin.skills`` so ``kai-tools``
stays the single home of agent tools; importing them from ``kai_skills`` is
supported for convenience.
"""
from kai_tools.builtin.skills import (  # noqa: F401
    MAX_INDEX_TOKENS,
    MAX_RESOURCE_VIEW_CHARS,
    MAX_SKILL_VIEW_CHARS,
    SkillViewTool,
    SkillsListTool,
)

__all__ = ["SkillViewTool", "SkillsListTool", "MAX_INDEX_TOKENS", "MAX_SKILL_VIEW_CHARS", "MAX_RESOURCE_VIEW_CHARS"]
