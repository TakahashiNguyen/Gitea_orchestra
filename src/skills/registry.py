"""Skill Registry.

Central registry for skill management, discovery, and execution.
All classes and functions use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from src.observability.logging import LoggingConfig
from src.skills.loader import Skill, SkillLoader, SkillMetadata, get_skill_loader

if TYPE_CHECKING:
    from collections.abc import Callable

logger = LoggingConfig.get_logger(__name__)


class SkillRegistry:
    """Central registry for managing skills.

    Provides high-level interface for skill discovery, validation, and execution.

    Attributes:
        loader: SkillLoader instance for loading skills.
    """

    def __init__(self, loader: SkillLoader | None = None) -> None:
        """Initialize the skill registry.

        Args:
            loader: Optional SkillLoader instance. Defaults to global loader.
        """
        self.loader = loader or get_skill_loader()
        self._tool_cache: dict[str, Callable[..., Any]] = {}

    def initialize(self) -> dict[str, SkillMetadata]:
        """Initialize the registry by loading all skills.

        Returns:
            Dictionary mapping skill names to SkillMetadata objects.
        """
        skills = self.loader.load_all()
        return {name: skill.metadata for name, skill in skills.items()}

    def get_skill(self, name: str) -> Skill | None:
        """Get a skill by name.

        Args:
            name: Skill name.

        Returns:
            Skill object if found, None otherwise.
        """
        return self.loader.get_skill(name)

    def get_skill_metadata(self, name: str) -> SkillMetadata | None:
        """Get skill metadata by name.

        Args:
            name: Skill name.

        Returns:
            SkillMetadata object if found, None otherwise.
        """
        skill = self.get_skill(name)
        return skill.metadata if skill else None

    def list_skills(
        self,
        category: str | None = None,
        agent: str | None = None,
        tag: str | None = None,
    ) -> list[SkillMetadata]:
        """List skills with optional filters.

        Args:
            category: Filter by category.
            agent: Filter by compatible agent role.
            tag: Filter by tag.

        Returns:
            List of SkillMetadata objects matching filters.
        """
        all_skills = self.loader.list_skills()

        filtered = all_skills
        if category:
            filtered = [s for s in filtered if s.category == category]
        if agent:
            filtered = [
                s for s in filtered if not s.compatible_agents or agent in s.compatible_agents
            ]
        if tag:
            filtered = [s for s in filtered if tag in s.tags]

        return filtered

    def search_skills(self, query: str) -> list[SkillMetadata]:
        """Search skills by name, description, or tags.

        Args:
            query: Search query string.

        Returns:
            List of matching SkillMetadata objects.
        """
        query_lower = query.lower()
        all_skills = self.loader.list_skills()

        results = []
        for skill in all_skills:
            if (
                query_lower in skill.name.lower()
                or query_lower in skill.description.lower()
                or any(query_lower in tag.lower() for tag in skill.tags)
            ):
                results.append(skill)

        return results

    def get_skills_for_context(
        self,
        agent_role: str,
        categories: list[str],
        trigger: str | None = None,
        payload: object | None = None,
    ) -> list[Skill]:
        """Get skill objects relevant for a specific context.

        Args:
            agent_role: Agent role name.
            categories: List of relevant categories.
            trigger: Optional trigger keyword.
            payload: Optional payload for context.

        Returns:
            List of Skill objects relevant for the context.
        """
        skill_names = self.loader.get_skills_for_agent(agent_role, categories, trigger, payload)
        skills: list[Skill] = []
        for name in skill_names:
            skill = self.loader.get_skill(name)
            if skill is not None:
                skills.append(skill)
        return skills

    def format_skills_for_prompt(
        self,
        agent_role: str,
        categories: list[str],
        trigger: str | None = None,
        payload: object | None = None,
    ) -> str:
        """Format relevant skills for LLM prompt.

        Args:
            agent_role: Agent role name.
            categories: List of relevant categories.
            trigger: Optional trigger keyword.
            payload: Optional payload for context.

        Returns:
            Formatted string for LLM prompt.
        """
        skill_names = self.loader.get_skills_for_agent(agent_role, categories, trigger, payload)
        return self.loader.format_skills_for_prompt(skill_names)

    def execute_tool(self, skill_name: str, tool_name: str, **kwargs: dict[str, Any]) -> object:
        """Execute a tool from a skill.

        Args:
            skill_name: Skill name.
            tool_name: Tool function name.
            **kwargs: Arguments to pass to the tool.

        Returns:
            Tool execution result.
        """
        return self.loader.execute_tool(skill_name, tool_name, **kwargs)

    def get_tool(self, skill_name: str, tool_name: str) -> Callable[..., Any] | None:
        """Get a tool function from a skill.

        Args:
            skill_name: Skill name.
            tool_name: Tool function name.

        Returns:
            Tool function if found, None otherwise.
        """
        return self.loader.get_tool(skill_name, tool_name)

    def register_tool_alias(self, alias: str, skill_name: str, tool_name: str) -> None:
        """Register an alias for a tool for easier access.

        Args:
            alias: Alias name.
            skill_name: Skill name.
            tool_name: Tool function name.
        """
        tool = self.get_tool(skill_name, tool_name)
        if tool:
            self._tool_cache[alias] = tool
            logger.debug("Registered tool alias", alias=alias, skill=skill_name, tool=tool_name)

    def get_cached_tool(self, alias: str) -> Callable[..., Any] | None:
        """Get a tool by its alias.

        Args:
            alias: Alias name.

        Returns:
            Tool function if found, None otherwise.
        """
        return self._tool_cache.get(alias)

    def validate_skill(self, name: str) -> dict[str, Any]:
        """Validate a skill's structure and dependencies.

        Args:
            name: Skill name.

        Returns:
            Dictionary with validation results:
            - valid: bool
            - issues: list of error strings
            - warnings: list of warning strings
            - metadata: skill metadata dict
        """
        skill = self.get_skill(name)
        if not skill:
            return {"valid": False, "error": "Skill not found"}

        issues = []
        warnings = []

        # Check required files
        if not (skill.path / "SKILL.md").exists():
            issues.append("Missing SKILL.md")

        # Check metadata
        if not skill.metadata.name:
            issues.append("Missing skill name")

        if not skill.metadata.description:
            warnings.append("Missing description")

        # Check dependencies
        for dep in skill.metadata.dependencies:
            if not self.get_skill(dep):
                issues.append(f"Missing dependency: {dep}")

        # Check tools module
        if skill.tools_module:
            tools = [attr for attr in dir(skill.tools_module) if not attr.startswith("_")]
            if not tools:
                warnings.append("Tools module has no public functions")

        return {
            "valid": len(issues) == 0,
            "issues": issues,
            "warnings": warnings,
            "metadata": skill.metadata.model_dump(),
        }

    def validate_all(self) -> dict[str, dict[str, Any]]:
        """Validate all loaded skills.

        Returns:
            Dictionary mapping skill names to validation results.
        """
        results = {}
        for name in self.loader._skills:
            results[name] = self.validate_skill(name)
        return results

    def reload(self) -> dict[str, SkillMetadata]:
        """Reload all skills.

        Returns:
            Dictionary mapping skill names to SkillMetadata objects.
        """
        self._tool_cache.clear()
        return self.initialize()


# Global registry instance
_registry: SkillRegistry | None = None


def get_skill_registry() -> SkillRegistry:
    """Get or create the global skill registry instance.

    Returns:
        Global SkillRegistry instance.
    """
    global _registry  # noqa: PLW0603  # singleton pattern
    if _registry is None:
        _registry = SkillRegistry()
    return _registry
