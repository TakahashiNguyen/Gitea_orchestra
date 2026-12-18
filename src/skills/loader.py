"""Dynamic Skill Loader.

Loads skills from the skills/ directory at runtime.
Supports SKILL.md, skill.yaml, and tools.py patterns.
All classes and functions use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import TYPE_CHECKING, Any

# pyyaml provides runtime support but CI lacks types-PyYAML stubs
import yaml
from pydantic import BaseModel, Field

from src.config import settings
from src.observability.logging import LoggingConfig

if TYPE_CHECKING:
    from collections.abc import Callable
    from types import ModuleType

logger = LoggingConfig.get_logger(__name__)

# Constants
_MIN_FRONTMATTER_PARTS: int = 3
_MSG_TOOL_NOT_FOUND: str = "Tool not found in skill: "


class SkillMetadata(BaseModel):
    """Metadata for a skill.

    Attributes:
        name: Unique skill name.
        version: Skill version (semver).
        description: Human-readable description.
        author: Skill author.
        category: Skill category for grouping.
        tags: List of tags for filtering.
        dependencies: List of required skill names.
        compatible_agents: List of compatible agent roles (empty = all).
        triggers: Keywords that trigger this skill.
        config_schema: JSON schema for skill configuration.
    """

    name: str
    version: str = "1.0.0"
    description: str = ""
    author: str = ""
    category: str = "general"
    tags: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    compatible_agents: list[str] = Field(default_factory=list)  # Empty means all agents
    triggers: list[str] = Field(default_factory=list)  # Keywords that trigger this skill
    config_schema: dict[str, Any] = Field(default_factory=dict)


class Skill(BaseModel):
    """A loaded skill with metadata and tools.

    Attributes:
        metadata: Skill metadata.
        path: Filesystem path to skill directory.
        markdown_content: Raw SKILL.md content.
        tools_module: Loaded tools.py module (if exists).
        config: Loaded configuration from config.yaml (if exists).
    """

    metadata: SkillMetadata
    path: Path
    markdown_content: str = ""
    tools_module: Any = None
    config: dict[str, Any] = Field(default_factory=dict)

    model_config = {"arbitrary_types_allowed": True}


class SkillLoader:
    """Dynamic skill loader that discovers and loads skills from the skills directory.

    Skill Structure:
        skills/
        ├── skill_name/
        │   ├── SKILL.md          # Human-readable documentation (required)
        │   ├── skill.yaml        # Machine-readable metadata (optional)
        │   ├── tools.py          # Python tools/functions (optional)
        │   └── config.yaml       # Skill configuration (optional)

    Attributes:
        skills_dir: Root directory containing skill subdirectories.
    """

    def __init__(self, skills_dir: Path | None = None) -> None:
        """Initialize the skill loader.

        Args:
            skills_dir: Root directory for skills. Defaults to settings.SKILLS_DIR.
        """
        self.skills_dir = skills_dir or Path(settings.SKILLS_DIR)
        self._skills: dict[str, Skill] = {}
        self._loaded = False

    def load_all(self) -> dict[str, Skill]:
        """Load all skills from the skills directory.

        Returns:
            Dictionary mapping skill names to Skill objects.
        """
        if self._loaded:
            return self._skills

        if not self.skills_dir.exists():
            logger.warning("Skills directory does not exist", path=str(self.skills_dir))
            self._loaded = True
            return self._skills

        for skill_dir in self.skills_dir.iterdir():
            if not skill_dir.is_dir():
                continue

            if skill_dir.name.startswith(".") or skill_dir.name == "__pycache__":
                continue

            try:
                skill = self._load_skill(skill_dir)
                if skill:
                    self._skills[skill.metadata.name] = skill
                    logger.info("Loaded skill", name=skill.metadata.name, path=str(skill_dir))
            except Exception as e:
                logger.exception("Failed to load skill", path=str(skill_dir), error=str(e))

        self._loaded = True
        logger.info("Skill loading complete", count=len(self._skills))
        return self._skills

    def _load_skill(self, skill_dir: Path) -> Skill | None:
        """Load a single skill from a directory.

        Args:
            skill_dir: Path to skill directory.

        Returns:
            Skill object if loaded successfully, None otherwise.
        """
        # Check for required SKILL.md
        skill_md_path = skill_dir / "SKILL.md"
        if not skill_md_path.exists():
            logger.warning("Skill missing SKILL.md", path=str(skill_dir))
            return None

        # Read markdown content
        markdown_content = skill_md_path.read_text(encoding="utf-8")

        # Load metadata from skill.yaml if exists
        metadata = self._load_metadata(skill_dir, skill_dir.name)

        # Load tools module if exists
        tools_module = self._load_tools(skill_dir)

        # Load config if exists
        config = self._load_config(skill_dir)

        return Skill(
            metadata=metadata,
            path=skill_dir,
            markdown_content=markdown_content,
            tools_module=tools_module,
            config=config,
        )

    def _load_metadata(self, skill_dir: Path, default_name: str) -> SkillMetadata:
        """Load skill metadata from skill.yaml or infer from SKILL.md.

        Args:
            skill_dir: Path to skill directory.
            default_name: Default name (directory name).

        Returns:
            SkillMetadata object.
        """
        yaml_path = skill_dir / "skill.yaml"

        if yaml_path.exists():
            with yaml_path.open(encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}
            return SkillMetadata(**data)

        # Infer from SKILL.md frontmatter or directory name
        return SkillMetadata(
            name=default_name,
            description=self._extract_description(skill_dir / "SKILL.md"),
        )

    def _extract_description(self, md_path: Path) -> str:
        """Extract description from SKILL.md frontmatter or first paragraph.

        Args:
            md_path: Path to SKILL.md file.

        Returns:
            Extracted description string (max 200 chars).
        """
        try:
            content = md_path.read_text(encoding="utf-8")

            # Check for YAML frontmatter
            if content.startswith("---"):
                parts = content.split("---", 2)
                if len(parts) >= _MIN_FRONTMATTER_PARTS:
                    frontmatter: dict[str, Any] = yaml.safe_load(parts[1]) or {}
                    description = frontmatter.get("description", "")
                    return str(description) if description else ""

            # Get first non-header paragraph
            lines = content.split("\n")
            for raw_line in lines:
                stripped = raw_line.strip()
                if stripped and not stripped.startswith("#"):
                    return stripped[:200]
        except Exception:
            pass

        return ""

    def _load_tools(self, skill_dir: Path) -> ModuleType | None:
        """Load tools.py module if it exists.

        Args:
            skill_dir: Path to skill directory.

        Returns:
            Loaded module object or None if not found/failed.
        """
        tools_path = skill_dir / "tools.py"
        if not tools_path.exists():
            return None

        try:
            spec = importlib.util.spec_from_file_location(
                f"skill_tools_{skill_dir.name}",
                tools_path,
            )
            if spec and spec.loader:
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                return module
        except Exception as e:
            logger.warning("Failed to load tools module", path=str(tools_path), error=str(e))

        return None

    def _load_config(self, skill_dir: Path) -> dict[str, Any]:
        """Load skill configuration from config.yaml if exists.

        Args:
            skill_dir: Path to skill directory.

        Returns:
            Configuration dictionary (empty if not found/failed).
        """
        config_path = skill_dir / "config.yaml"
        if not config_path.exists():
            return {}

        try:
            with config_path.open(encoding="utf-8") as f:
                return yaml.safe_load(f) or {}
        except Exception as e:
            logger.warning("Failed to load skill config", path=str(config_path), error=str(e))
            return {}

    def get_skill(self, name: str) -> Skill | None:
        """Get a skill by name.

        Args:
            name: Skill name.

        Returns:
            Skill object if found, None otherwise.
        """
        if not self._loaded:
            self.load_all()
        return self._skills.get(name)

    def get_skills_for_agent(
        self,
        agent_role: str,
        categories: list[str],
        trigger: str | None = None,
        _payload: object | None = None,
    ) -> list[str]:
        """Get relevant skill names for an agent based on role, categories, and trigger.

        Args:
            agent_role: Agent role name.
            categories: List of relevant categories.
            trigger: Optional trigger keyword.
            _payload: Optional payload for context (unused).

        Returns:
            List of skill names that should be loaded for this agent/task.
        """
        if not self._loaded:
            self.load_all()

        relevant_skills = []

        for skill_name, skill in self._skills.items():
            metadata = skill.metadata

            # Check agent compatibility
            if metadata.compatible_agents and agent_role not in metadata.compatible_agents:
                continue

            # Check category match
            if (
                categories
                and metadata.category not in categories
                and not any(cat in metadata.tags for cat in categories)
            ):
                continue

            # Check trigger match
            if trigger and metadata.triggers:
                trigger_lower = trigger.lower()
                if not any(t.lower() in trigger_lower for t in metadata.triggers):
                    continue

            relevant_skills.append(skill_name)

        return relevant_skills

    def format_skills_for_prompt(self, skill_names: list[str]) -> str:
        """Format skills for inclusion in LLM prompt.

        Args:
            skill_names: List of skill names to format.

        Returns:
            Formatted string for LLM prompt.
        """
        if not skill_names:
            return ""

        parts = []
        for name in skill_names:
            skill = self._skills.get(name)
            if not skill:
                continue

            parts.append(f"### Skill: {skill.metadata.name} (v{skill.metadata.version})")
            parts.append(f"Category: {skill.metadata.category}")
            parts.append(f"Description: {skill.metadata.description}")

            if skill.metadata.tags:
                parts.append(f"Tags: {', '.join(skill.metadata.tags)}")

            # Include markdown content (truncated)
            if skill.markdown_content:
                content = skill.markdown_content[:2000]
                parts.append(f"Documentation:\n{content}")

            # Include available tools
            if skill.tools_module:
                tools = [attr for attr in dir(skill.tools_module) if not attr.startswith("_")]
                if tools:
                    parts.append(f"Available Tools: {', '.join(tools)}")

            parts.append("---")

        return "\n".join(parts)

    def get_tool(self, skill_name: str, tool_name: str) -> Callable[..., Any] | None:
        """Get a specific tool function from a skill.

        Args:
            skill_name: Skill name.
            tool_name: Tool function name.

        Returns:
            Tool function if found, None otherwise.
        """
        skill = self.get_skill(skill_name)
        if not skill or not skill.tools_module:
            return None

        return getattr(skill.tools_module, tool_name, None)

    def execute_tool(self, skill_name: str, tool_name: str, **kwargs: dict[str, Any]) -> object:
        """Execute a tool from a skill.

        Args:
            skill_name: Skill name.
            tool_name: Tool function name.
            **kwargs: Arguments to pass to the tool.

        Returns:
            Tool execution result.

        Raises:
            ValueError: If tool not found.
        """
        tool = self.get_tool(skill_name, tool_name)
        if not tool:
            raise ValueError(_MSG_TOOL_NOT_FOUND + f"{tool_name} in skill {skill_name}")

        return tool(**kwargs)

    def list_skills(self) -> list[SkillMetadata]:
        """List all loaded skills metadata.

        Returns:
            List of SkillMetadata objects.
        """
        if not self._loaded:
            self.load_all()
        return [skill.metadata for skill in self._skills.values()]

    def reload(self) -> dict[str, Skill]:
        """Reload all skills.

        Returns:
            Dictionary mapping skill names to Skill objects.
        """
        self._skills.clear()
        self._loaded = False
        return self.load_all()


# Global skill loader instance
_skill_loader: SkillLoader | None = None


def get_skill_loader() -> SkillLoader:
    """Get or create the global skill loader instance.

    Returns:
        Global SkillLoader instance.
    """
    global _skill_loader  # noqa: PLW0603  # singleton pattern
    if _skill_loader is None:
        _skill_loader = SkillLoader()
    return _skill_loader
