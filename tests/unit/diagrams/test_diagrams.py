"""Tests for DiagramValidator."""

import pytest

from src.orchestra.diagrams import DiagramValidator


class TestIsPlantuml:
    """Tests for is_plantuml static method."""

    def test_valid_plantuml(self) -> None:
        """Valid PlantUML returns True."""
        text = "@startuml\nAlice -> Bob: hello\n@enduml"
        assert DiagramValidator.is_plantuml(text) is True

    def test_missing_startuml(self) -> None:
        """Missing @startuml returns False."""
        text = "Alice -> Bob: hello\n@enduml"
        assert DiagramValidator.is_plantuml(text) is False

    def test_missing_enduml(self) -> None:
        """Missing @enduml returns False."""
        text = "@startuml\nAlice -> Bob: hello"
        assert DiagramValidator.is_plantuml(text) is False

    def test_empty_string(self) -> None:
        """Empty string returns False."""
        assert DiagramValidator.is_plantuml("") is False

    def test_mermaid_not_plantuml(self) -> None:
        """Mermaid diagram returns False."""
        text = "```mermaid\ngraph TD\nA --> B\n```"
        assert DiagramValidator.is_plantuml(text) is False


class TestValidate:
    """Tests for validate static method."""

    def test_valid_activity(self) -> None:
        """Valid activity diagram passes."""
        diagram = "@startuml\nstart\n:Hello;\n@enduml"
        result = DiagramValidator.validate(diagram, "activity")
        assert result == diagram

    def test_valid_sequence(self) -> None:
        """Valid sequence diagram passes."""
        diagram = "@startuml\nAlice -> Bob: hi\n@enduml"
        result = DiagramValidator.validate(diagram, "sequence")
        assert result == diagram

    def test_empty_diagram_raises(self) -> None:
        """Empty diagram raises ValueError."""
        with pytest.raises(ValueError, match=r"activity: Diagram is empty"):
            DiagramValidator.validate("", "activity")

    def test_whitespace_diagram_raises(self) -> None:
        """Whitespace-only diagram raises ValueError."""
        with pytest.raises(ValueError, match=r"sequence: Diagram is empty"):
            DiagramValidator.validate("   \n\t  ", "sequence")

    def test_mermaid_raises(self) -> None:
        """Mermaid syntax raises ValueError."""
        diagram = "```mermaid\ngraph TD\nA --> B\n```"
        with pytest.raises(ValueError, match=r"activity: uses Mermaid, use PlantUML"):
            DiagramValidator.validate(diagram, "activity")

    def test_missing_delimiters_raises(self) -> None:
        """Missing @startuml/@enduml raises ValueError."""
        diagram = "Alice -> Bob: hi"
        with pytest.raises(ValueError, match=r"sequence: missing @startuml/@enduml delimiters"):
            DiagramValidator.validate(diagram, "sequence")


class TestValidateProposalDiagrams:
    """Tests for validate_proposal_diagrams static method."""

    def test_both_valid(self) -> None:
        """Both activity and sequence valid."""
        diagrams = {
            "activity": "@startuml\nstart\n:end;\n@enduml",
            "sequence": "@startuml\nA -> B\n@enduml",
        }
        result = DiagramValidator.validate_proposal_diagrams(diagrams)
        assert result == diagrams

    def test_only_activity(self) -> None:
        """Only activity diagram present."""
        diagrams = {"activity": "@startuml\nstart\n:end;\n@enduml"}
        result = DiagramValidator.validate_proposal_diagrams(diagrams)
        assert result == diagrams

    def test_only_sequence(self) -> None:
        """Only sequence diagram present."""
        diagrams = {"sequence": "@startuml\nA -> B\n@enduml"}
        result = DiagramValidator.validate_proposal_diagrams(diagrams)
        assert result == diagrams

    def test_empty_dict(self) -> None:
        """Empty dict passes."""
        assert DiagramValidator.validate_proposal_diagrams({}) == {}

    def test_empty_activity_skipped(self) -> None:
        """Empty activity string is skipped (valid for default diagrams)."""
        diagrams = {"activity": "", "sequence": "@startuml\nA -> B\n@enduml"}
        result = DiagramValidator.validate_proposal_diagrams(diagrams)
        assert result == diagrams

    def test_empty_sequence_skipped(self) -> None:
        """Empty sequence string is skipped (valid for default diagrams)."""
        diagrams = {"activity": "@startuml\nstart\n@enduml", "sequence": ""}
        result = DiagramValidator.validate_proposal_diagrams(diagrams)
        assert result == diagrams

    def test_both_empty_skipped(self) -> None:
        """Both empty strings pass validation (valid for default diagrams)."""
        assert DiagramValidator.validate_proposal_diagrams({"activity": "", "sequence": ""}) == {
            "activity": "",
            "sequence": "",
        }

    def test_invalid_activity_raises(self) -> None:
        """Invalid activity raises ValueError."""
        diagrams = {"activity": "not plantuml"}
        with pytest.raises(ValueError, match=r"activity: missing @startuml/@enduml delimiters"):
            DiagramValidator.validate_proposal_diagrams(diagrams)

    def test_invalid_sequence_raises(self) -> None:
        """Invalid sequence raises ValueError."""
        diagrams = {"sequence": "```mermaid\ngraph TD\nA --> B\n```"}
        with pytest.raises(ValueError, match=r"sequence: uses Mermaid, use PlantUML"):
            DiagramValidator.validate_proposal_diagrams(diagrams)
