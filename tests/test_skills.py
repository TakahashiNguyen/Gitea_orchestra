"""Tests for skills module."""

import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

from src.skills.loader import SkillLoader
from src.skills.registry import SkillRegistry

EXPECTED_SKILL_COUNT = 2


class TestSkillLoader:
    """Tests for SkillLoader."""

    @pytest.fixture
    def temp_skills_dir(self) -> Iterator[Path]:
        """Create a temporary skills directory structure."""
        with tempfile.TemporaryDirectory() as tmpdir:
            skills_dir = Path(tmpdir)

            # Create a sample skill
            skill_dir = skills_dir / "test-skill"
            skill_dir.mkdir()

            # Create skill manifest
            manifest = skill_dir / "skill.yaml"
            manifest.write_text("""
name: test-skill
version: "1.0.0"
description: Test skill for unit testing
author: Test Author
tags: [test, unit]
compatible_agents: ["architect", "coder"]
""")

            # Create SKILL.md
            skill_md = skill_dir / "SKILL.md"
            skill_md.write_text("# Test Skill\n\nA test skill for unit testing.")

            # Create tools module
            tools_file = skill_dir / "tools.py"
            tools_file.write_text("""
from typing import Dict, Any

def test_tool(input_data: str) -> Dict[str, Any]:
    \"\"\"A test tool.\"\"\"
    return {"result": f"processed: {input_data}"}

def another_tool(value: int) -> int:
    \"\"\"Another test tool.\"\"\"
    return value * 2
""")

            yield skills_dir

    def test_skill_loader_initialization(self, temp_skills_dir: Path) -> None:
        """Test SkillLoader initialization."""
        loader = SkillLoader(skills_dir=temp_skills_dir)
        assert loader.skills_dir == temp_skills_dir

    def test_skill_loader_loads_skills(self, temp_skills_dir: Path) -> None:
        """Test SkillLoader loads skills."""
        loader = SkillLoader(skills_dir=temp_skills_dir)
        skills = loader.load_all()

        assert "test-skill" in skills
        assert skills["test-skill"].metadata.name == "test-skill"
        assert skills["test-skill"].metadata.version == "1.0.0"

    def test_skill_loader_loads_tools(self, temp_skills_dir: Path) -> None:
        """Test SkillLoader loads tools from skill."""
        loader = SkillLoader(skills_dir=temp_skills_dir)
        loader.load_all()
        skill = loader.get_skill("test-skill")

        assert skill is not None
        assert skill.tools_module is not None
        assert hasattr(skill.tools_module, "test_tool")
        assert hasattr(skill.tools_module, "another_tool")

    def test_skill_loader_get_skills_for_agent(self, temp_skills_dir: Path) -> None:
        """Test getting skills for specific agent role."""
        loader = SkillLoader(skills_dir=temp_skills_dir)
        loader.load_all()

        # Test with architect role (should match compatible_agents)
        skills = loader.get_skills_for_agent("architect", categories=["test"])
        assert "test-skill" in skills

        # Test with non-compatible agent
        skills = loader.get_skills_for_agent("security", categories=["test"])
        assert "test-skill" not in skills

    def test_skill_loader_invalid_skill(self, temp_skills_dir: Path) -> None:
        """Test loading non-existent skill."""
        loader = SkillLoader(skills_dir=temp_skills_dir)
        loader.load_all()

        skill = loader.get_skill("non-existent")
        assert skill is None

    def test_skill_loader_missing_tools_file(self, temp_skills_dir: Path) -> None:
        """Test skill without tools.py."""
        # Create skill without tools.py
        skill_dir = temp_skills_dir / "no-tools-skill"
        skill_dir.mkdir()
        (skill_dir / "skill.yaml").write_text("""
name: no-tools-skill
version: "1.0.0"
description: Skill without tools
""")
        (skill_dir / "SKILL.md").write_text("# No Tools Skill\n\nSkill without tools.")

        loader = SkillLoader(skills_dir=temp_skills_dir)
        loader.load_all()
        skill = loader.get_skill("no-tools-skill")

        assert skill is not None
        assert skill.tools_module is None

    def test_skill_loader_format_skills_for_prompt(self, temp_skills_dir: Path) -> None:
        """Test formatting skills for prompt."""
        loader = SkillLoader(skills_dir=temp_skills_dir)
        loader.load_all()

        formatted = loader.format_skills_for_prompt(["test-skill"])
        assert "test-skill" in formatted
        assert "Test skill for unit testing" in formatted


class TestSkillRegistry:
    """Tests for SkillRegistry."""

    def test_registry_initialization(self) -> None:
        """Test SkillRegistry initialization."""
        registry = SkillRegistry()
        # Registry uses loader internally
        assert registry.loader is not None

    def test_registry_initialize(self) -> None:
        """Test registry initialization loads skills."""
        with tempfile.TemporaryDirectory() as tmpdir:
            skills_dir = Path(tmpdir)
            skill_dir = skills_dir / "test-skill"
            skill_dir.mkdir()
            (skill_dir / "skill.yaml").write_text("""
name: test-skill
version: "1.0.0"
description: Test skill
""")
            (skill_dir / "SKILL.md").write_text("# Test Skill\n\nTest skill.")

            loader = SkillLoader(skills_dir=skills_dir)
            registry = SkillRegistry(loader=loader)
            skills = registry.initialize()

            assert "test-skill" in skills
            assert skills["test-skill"].name == "test-skill"

    def test_get_skill(self) -> None:
        """Test getting a skill by name."""
        with tempfile.TemporaryDirectory() as tmpdir:
            skills_dir = Path(tmpdir)
            skill_dir = skills_dir / "test-skill"
            skill_dir.mkdir()
            (skill_dir / "skill.yaml").write_text("""
name: test-skill
version: "1.0.0"
description: Test skill
""")
            (skill_dir / "SKILL.md").write_text("# Test Skill\n\nTest skill.")

            loader = SkillLoader(skills_dir=skills_dir)
            registry = SkillRegistry(loader=loader)
            registry.initialize()

            skill = registry.get_skill("test-skill")
            assert skill is not None
            assert skill.metadata.name == "test-skill"

    def test_get_nonexistent_skill(self) -> None:
        """Test getting non-existent skill returns None."""
        with tempfile.TemporaryDirectory() as tmpdir:
            skills_dir = Path(tmpdir)
            loader = SkillLoader(skills_dir=skills_dir)
            registry = SkillRegistry(loader=loader)
            registry.initialize()

            skill = registry.get_skill("non-existent")
            assert skill is None

    def test_list_skills(self) -> None:
        """Test listing all skills with filters."""
        with tempfile.TemporaryDirectory() as tmpdir:
            skills_dir = Path(tmpdir)

            # Create two skills
            for name in ["skill1", "skill2"]:
                skill_dir = skills_dir / name
                skill_dir.mkdir()
                (skill_dir / "skill.yaml").write_text(f"""
name: {name}
version: "1.0.0"
description: {name} description
category: test
tags: [test]
compatible_agents: ["architect"]
""")
                (skill_dir / "SKILL.md").write_text(f"# {name}\n\n{name} description.")

            loader = SkillLoader(skills_dir=skills_dir)
            registry = SkillRegistry(loader=loader)
            registry.initialize()

            skills = registry.list_skills()
            assert len(skills) == EXPECTED_SKILL_COUNT

            # Filter by category
            skills = registry.list_skills(category="test")
            assert len(skills) == EXPECTED_SKILL_COUNT

            # Filter by agent
            skills = registry.list_skills(agent="architect")
            assert len(skills) == EXPECTED_SKILL_COUNT

            skills = registry.list_skills(agent="security")
            assert len(skills) == 0

    def test_search_skills(self) -> None:
        """Test searching skills by query."""
        with tempfile.TemporaryDirectory() as tmpdir:
            skills_dir = Path(tmpdir)
            skill_dir = skills_dir / "test-skill"
            skill_dir.mkdir()
            (skill_dir / "skill.yaml").write_text("""
name: test-skill
version: "1.0.0"
description: A test skill for unit testing
tags: [test, unit]
""")
            (skill_dir / "SKILL.md").write_text("# Test Skill\n\nA test skill for unit testing.")

            loader = SkillLoader(skills_dir=skills_dir)
            registry = SkillRegistry(loader=loader)
            registry.initialize()

            results = registry.search_skills("test")
            assert len(results) == 1
            assert results[0].name == "test-skill"

            results = registry.search_skills("unit")
            assert len(results) == 1

            results = registry.search_skills("nonexistent")
            assert len(results) == 0

    def test_get_skills_for_context(self) -> None:
        """Test getting skills for a specific context."""
        with tempfile.TemporaryDirectory() as tmpdir:
            skills_dir = Path(tmpdir)
            skill_dir = skills_dir / "test-skill"
            skill_dir.mkdir()
            (skill_dir / "skill.yaml").write_text("""
name: test-skill
version: "1.0.0"
description: Test skill
category: test
tags: [test]
compatible_agents: ["architect"]
""")
            (skill_dir / "SKILL.md").write_text("# Test Skill\n\nTest skill.")

            loader = SkillLoader(skills_dir=skills_dir)
            registry = SkillRegistry(loader=loader)
            registry.initialize()

            skills = registry.get_skills_for_context(
                agent_role="architect", categories=["test"], trigger="test trigger"
            )
            assert len(skills) == 1
            assert skills[0].metadata.name == "test-skill"
