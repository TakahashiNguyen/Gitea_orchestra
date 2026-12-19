"""Diagram validation utilities for PlantUML diagrams."""

from __future__ import annotations

_EMPTY = "Diagram is empty"
_MERMAID = "uses Mermaid, use PlantUML"
_INVALID = "missing @startuml/@enduml delimiters"


class DiagramValidator:
    """Validates diagram content to ensure PlantUML compliance."""

    @staticmethod
    def is_plantuml(text: str) -> bool:
        """Check if text contains valid PlantUML delimiters.

        Args:
            text: The diagram text to check.

        Returns:
            True if text contains both @startuml and @enduml, False otherwise.
        """
        return "@startuml" in text and "@enduml" in text

    @staticmethod
    def validate(diagram: str, label: str) -> str:
        """Validate a single diagram string.

        Args:
            diagram: The diagram text to validate.
            label: A label for the diagram (e.g., "activity", "sequence").

        Returns:
            The original diagram text if valid.

        Raises:
            ValueError: If diagram contains Mermaid syntax or lacks PlantUML delimiters.
        """
        if not diagram or not diagram.strip():
            raise ValueError(label + ": " + _EMPTY)

        if "```mermaid" in diagram:
            raise ValueError(label + ": " + _MERMAID)

        if not DiagramValidator.is_plantuml(diagram):
            raise ValueError(label + ": " + _INVALID)

        return diagram

    @staticmethod
    def validate_proposal_diagrams(diagrams: dict[str, str]) -> dict[str, str]:
        """Validate all diagrams in a proposal dict.

        Args:
            diagrams: Dict with 'activity' and/or 'sequence' keys.
                Empty strings are skipped (no validation required).

        Returns:
            The original dict if all diagrams are valid.

        Raises:
            ValueError: If any diagram is invalid.
        """
        for key in ("activity", "sequence"):
            if diagrams.get(key):
                DiagramValidator.validate(diagrams[key], key)
        return diagrams
