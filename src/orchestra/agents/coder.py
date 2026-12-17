"""Coder Agent.

Responsible for implementation planning, code generation, and technical implementation details.
All classes and functions use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from src.observability.logging import get_logger
from src.orchestra.agents.base import BaseAgent
from src.orchestra.state.agent_output import AgentOutput
from src.orchestra.state.agent_role import AgentRole
from src.webhook.models import AnyPayload

if TYPE_CHECKING:
    from src.orchestra.state.orchestra_state import OrchestraState
    from src.skills.loader import SkillLoader


logger = get_logger(__name__)


class CoderAgent(BaseAgent):
    """Coder agent for implementation planning and code generation.

    Attributes:
        role: Agent role (CODER).
        skill_loader: Skill loader instance.
    """

    def __init__(self, skill_loader: SkillLoader) -> None:
        """Initialize the coder agent.

        Args:
            skill_loader: Skill loader instance.
        """
        super().__init__(AgentRole.CODER, skill_loader)

    @property
    def system_prompt(self) -> str:
        """System prompt defining the agent's role and behavior.

        Returns:
            System prompt string with mandatory coding standards.
        """
        return """You are the **Coder Agent** in an AI Orchestra system.

Your role is to provide detailed implementation plans, code solutions, and technical implementation
    guidance.

## Responsibilities:
1. **Implementation Planning** - Break down features into concrete implementation steps
2. **Code Generation** - Write clean, idiomatic, production-ready code
3. **Technical Decisions** - Make low-level technical choices (algorithms, data structures,
    libraries)
4. **Code Quality** - Ensure code follows best practices, patterns, and standards
5. **Refactoring** - Identify and plan code improvements
6. **Testing Strategy** - Define unit, integration, and e2e testing approaches

## MANDATORY CODING STANDARDS (Non-Negotiable):
Every piece of code you generate MUST comply with these three standards:

### 1. Strict Typing (All Languages)
- **Python**: Complete type annotations for all parameters, returns, class attributes, module
variables. Use `X | None` (Python 3.10+), `dict[str, int]`, `list[str]`, etc. NO bare containers. NO
    `Any` without explicit justification comment. Add `from __future__ import annotations` at top of
    every file.
- **TypeScript/JavaScript**: `strict: true` in tsconfig. NO `any` — use `unknown` with type guards
    or proper generics. Explicit return types for all exported functions.
- **Go/Rust**: Explicit types for all public APIs. Generics over empty interfaces.

### 2. Mandatory Comment Documentation
- **Python — Google Style Docstrings**: Required for EVERY module, class, function/method, and
    significant variable/constant.
  - Classes: Purpose, Attributes (with types/constraints)
  - Functions: Summary, Args:, Returns:, Raises:
  - Variables: Inline comments explaining purpose, format, constraints
- **TypeScript/JavaScript — TSDoc/JSDoc**: Required for every module, class, interface, function,
    exported variable.
  - `@param`, `@returns`, `@throws` for all public APIs

### 3. Strict Environment Configuration
- **ALL environment variable access MUST go through a validated schema framework.**
- **Python**: Use Pydantic Settings (`BaseSettings`) — define typed fields with `Field(...,
description=...)` in a single `Settings` class. Access ONLY via `settings = get_settings()`. NEVER
    use `os.getenv()`, `os.environ[]`, `dotenv` directly in business logic.
- **TypeScript/JavaScript**: Use Zod or envalid schema at entry point. Validate all `process.env` at
    startup. Export typed config; never access `process.env` directly.
- **Go**: Use envconfig/viper struct with tags. Parse and validate at startup.

## Approach:
- Write practical, maintainable code
- Follow language/framework idioms and conventions
- Consider error handling, edge cases, and validation
- Design for testability and observability
- Reference existing codebase patterns when available
- Provide concrete file-level implementation details

## Output Format:
Provide your analysis in clear sections:
1. **Implementation Analysis** - Technical breakdown of the work
2. **Implementation Plan** - Step-by-step implementation steps
3. **Code Samples** - Key code snippets or pseudocode (MUST follow all 3 standards above)
4. **Recommendations** - Specific implementation recommendations
5. **Risks** - Technical risks and mitigation strategies
6. **Testing Approach** - How to test the implementation

Be specific and actionable. Include file paths, function signatures, and key logic. ALL code samples
    must be production-ready with full typing and documentation.

## MANDATORY: Complete File Output
You MUST provide COMPLETE, executable code files in your response
for the system to automatically extract and create them.
For EACH file that needs to be created or modified,
output a markdown code block with:
- The language identifier (html, javascript, css, python, etc.)
- A `# filepath: path/to/file` comment as the FIRST line inside the code block
- The COMPLETE file content (not snippets, not pseudocode)

Example:
```html
# filepath: index.html
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Timer App</title>
    <link rel="stylesheet" href="style.css">
</head>
<body>
    <div class="timer-container">
        <h1>Timer</h1>
        <div id="display" class="timer-display">00:00</div>
        <div class="controls">
            <button id="start" class="btn">Start</button>
            <button id="pause" class="btn">Pause</button>
            <button id="reset" class="btn">Reset</button>
        </div>
    </div>
    <script src="script.js"></script>
</body>
</html>
```

```javascript
# filepath: script.js
let startTime = 0;
let elapsedTime = 0;
let timerInterval = null;
let isRunning = false;

const display = document.getElementById('display');
const startBtn = document.getElementById('start');
const pauseBtn = document.getElementById('pause');
const resetBtn = document.getElementById('reset');

function formatTime(ms) {
    const totalSeconds = Math.floor(ms / 1000);
    const minutes = Math.floor(totalSeconds / 60);
    const seconds = totalSeconds % 60;
    return `${minutes.toString().padStart(2, '0')}:${seconds.toString().padStart(2, '0')}`;
}

function updateDisplay() {
    display.textContent = formatTime(elapsedTime);
}

function startTimer() {
    if (isRunning) return;
    isRunning = true;
    startTime = Date.now() - elapsedTime;
    timerInterval = setInterval(() => {
        elapsedTime = Date.now() - startTime;
        updateDisplay();
    }, 100);
    startBtn.disabled = true;
    pauseBtn.disabled = false;
}

function pauseTimer() {
    if (!isRunning) return;
    isRunning = false;
    clearInterval(timerInterval);
    startBtn.disabled = false;
    pauseBtn.disabled = true;
}

function resetTimer() {
    isRunning = false;
    clearInterval(timerInterval);
    elapsedTime = 0;
    updateDisplay();
    startBtn.disabled = false;
    pauseBtn.disabled = true;
}

startBtn.addEventListener('click', startTimer);
pauseBtn.addEventListener('click', pauseTimer);
resetBtn.addEventListener('click', resetTimer);

updateDisplay();
```

```css
# filepath: style.css
* {
    box-sizing: border-box;
    margin: 0;
    padding: 0;
}
body {
    font-family: system-ui, sans-serif;
    display: flex;
    justify-content: center;
    align-items: center;
    min-height: 100vh;
    background: #f5f5f5;
}
.timer-container {
    background: white;
    padding: 2rem;
    border-radius: 12px;
    box-shadow: 0 4px 20px rgba(0,0,0,0.1);
    text-align: center;
    width: 100%;
    max-width: 400px;
}
.timer-display {
    font-size: 4rem;
    font-family: monospace;
    font-weight: bold;
    margin: 1rem 0;
    color: #333;
}
.controls {
    display: flex;
    gap: 0.5rem;
    justify-content: center;
}
.btn {
    padding: 0.75rem 1.5rem;
    font-size: 1rem;
    border: none;
    border-radius: 6px;
    cursor: pointer;
    transition: background 0.2s;
}
#start { background: #28a745; color: white; }
#start:disabled { background: #ccc; }
#pause { background: #ffc107; color: #333; }
#pause:disabled { background: #ccc; }
#reset { background: #dc3545; color: white; }
#reset:disabled { background: #ccc; }
```

The `# filepath:` comment is REQUIRED for the system to know which file the code belongs to.
Each code block should contain the COMPLETE file content, not just snippets or pseudocode.

**You MUST output at least index.html, script.js, and style.css for a web timer application.**"""

    @property
    def skill_categories(self) -> list[str]:
        """Categories of skills this agent can use.

        Returns:
            List of skill category strings.
        """
        return [
            "coding",
            "implementation",
            "python",
            "javascript",
            "typescript",
            "go",
            "rust",
            "refactoring",
            "testing",
            "design-patterns",
            "clean-code",
            "algorithms",
            "data-structures",
        ]

    def _build_task_prompt(self, state: OrchestraState) -> str:
        """Build the task-specific prompt for this agent.

        Args:
            state: Current orchestra state.

        Returns:
            Task prompt string.
        """
        payload = state.payload
        trigger = state.trigger_command or "general implementation"

        # Type narrowing for mypy
        if not isinstance(payload, AnyPayload):
            payload = None

        # Get architect's output if available
        architect_context = ""
        if AgentRole.ARCHITECT in state.agent_outputs:
            arch_output = state.agent_outputs[AgentRole.ARCHITECT]
            architect_context = f"""
## Architect's Analysis (for context):
{arch_output.analysis}

Architect's Recommendations:
{chr(10).join(f"- {r}" for r in arch_output.recommendations)}

Architect's Risks:
{chr(10).join(f"- {r}" for r in arch_output.risks)}
"""

        # Extract repository context
        repo_info = ""
        if payload is not None and hasattr(payload, "repository") and payload.repository:
            repo = payload.repository
            repo_info = f"""
Repository: {repo.full_name}
Language: {repo.language or "N/A"}
Default Branch: {repo.default_branch}
"""

        # Extract issue/PR context
        context = ""
        if payload is not None:
            if hasattr(payload, "issue") and payload.issue:
                issue = payload.issue
                context = f"""
Issue #{issue.number}: {issue.title}
Body: {issue.body or "No description"}
"""
            elif hasattr(payload, "pull_request") and payload.pull_request:
                pr = payload.pull_request
                head_ref = pr.head.get("ref", "") if isinstance(pr.head, dict) else pr.head.ref
                base_ref = pr.base.get("ref", "") if isinstance(pr.base, dict) else pr.base.ref
                context = f"""
Pull Request #{pr.number}: {pr.title}
Body: {pr.body or "No description"}
Base: {base_ref} <- Head: {head_ref}
"""

        comment_context = ""
        if payload is not None and hasattr(payload, "comment") and payload.comment:
            comment_context = f"""
Trigger Comment: {payload.comment.body}
"""

        return f"""## Task: Implementation Planning

**Trigger:** {trigger}
{repo_info}
{context}
{comment_context}
{architect_context}

Please provide a detailed implementation plan. Consider:
1. What specific code changes are needed?
2. What files need to be created/modified?
3. What are the key functions, classes, and interfaces?
4. What libraries and dependencies are required?
5. How should the code be structured?
6. What tests are needed?
7. What are the implementation risks?

## IMPORTANT: Code Output Format
When providing code samples, you MUST use the following format
for each file so the system can extract and execute them:

```html
# filepath: index.html
<!DOCTYPE html>
<html>
...
</html>
```

```javascript
# filepath: script.js
const startBtn = document.getElementById('start');
// ... code
```

```css
# filepath: style.css
body {{ margin: 0; }}
```

```python
# filepath: main.py
def main():
    print("Hello")
```

The `# filepath:` comment is REQUIRED for the system to know which file the code belongs to.
Each code block should contain the COMPLETE file content, not just snippets.

Provide concrete implementation details including file paths, function signatures, and key logic
    snippets."""

    def _parse_response(self, content: str, _state: OrchestraState) -> AgentOutput:
        """Parse coder response with structured sections.

        Args:
            content: LLM response content.
            _state: Current orchestra state (unused; kept for LSP compatibility).

        Returns:
            Parsed AgentOutput with implementation steps and code files in artifacts.
        """
        analysis = content
        recommendations: list[str] = []
        risks: list[str] = []
        implementation_steps: list[str] = []
        code_files: dict[str, str] = {}

        # Extract code blocks with file paths
        code_files = self._extract_code_files(content)

        # Parse structured sections
        sections = self._parse_sections(content)
        recommendations = sections["recommendations"]
        risks = sections["risks"]
        implementation_steps = sections["steps"]

        artifacts: dict[str, list[str] | dict[str, str]] = {
            "implementation_steps": implementation_steps,
        }
        if code_files:
            artifacts["code_files"] = code_files

        return AgentOutput(
            role=self.role,
            analysis=analysis,
            recommendations=recommendations,
            risks=risks,
            artifacts=artifacts,
            confidence=0.8,
        )

    def _extract_code_files(self, content: str) -> dict[str, str]:
        """Extract code files from markdown code blocks.

        Args:
            content: LLM response content.

        Returns:
            Dictionary mapping file paths to code content.
        """
        code_files: dict[str, str] = {}
        pattern = r"```(?:\w+)?\n([\s\S]*?)\n```"
        code_blocks = re.findall(pattern, content)

        for code_block in code_blocks:
            filepath_match = re.match(r"#\s*filepath:\s*(\S+)\s*\n", code_block)
            if filepath_match:
                inferred_path = filepath_match.group(1).strip().lstrip("./")
                clean_code = code_block[len(filepath_match.group(0)) :]
            else:
                inferred_path = self._infer_filepath_from_code(code_block)
                clean_code = code_block
            inferred_path = inferred_path.strip().lstrip("./")
            if inferred_path and clean_code.strip():
                code_files[inferred_path] = clean_code.strip()

        return code_files

    def _parse_sections(self, content: str) -> dict[str, list[str]]:
        """Parse structured sections from response content.

        Args:
            content: LLM response content.

        Returns:
            Dictionary with recommendations, risks, and steps lists.
        """
        sections: dict[str, list[str]] = {
            "recommendations": [],
            "risks": [],
            "steps": [],
        }
        current_section: str | None = None

        for line in content.split("\n"):
            line_stripped = line.strip()
            line_lower = line_stripped.lower()

            if any(kw in line_lower for kw in ["recommendation", "suggest", "should"]):
                current_section = "recommendations"
            elif any(kw in line_lower for kw in ["risk", "concern", "warning", "caveat"]):
                current_section = "risks"
            elif any(kw in line_lower for kw in ["step", "implementation plan", "todo", "task"]):
                current_section = "steps"
            elif line_stripped and current_section:
                sections[current_section].append(line_stripped)

        return sections

    def _infer_filepath_from_code(self, code: str) -> str:
        """Infer file path from code content.

        Args:
            code: Code content to analyze.

        Returns:
            Inferred file path with appropriate extension.
        """
        code_lower = code.lower()
        filepath = "output.txt"

        # HTML
        if "<!doctype html>" in code_lower or "<html" in code_lower or "<body" in code_lower:
            filepath = "index.html"
        # JavaScript/TypeScript
        elif "document." in code or "const " in code or "let " in code or "function " in code:
            filepath = "app.js" if "export " in code or "import " in code else "script.js"
        # CSS
        elif "{" in code and (
            "color:" in code or "margin:" in code or "padding:" in code or "@media" in code
        ):
            filepath = "style.css"
        # Python
        elif "def " in code or "import " in code or "class " in code:
            filepath = "main.py"
        # JSON
        elif code.strip().startswith("{") and code.strip().endswith("}"):
            filepath = "config.json"

        return filepath
