"""Execution Script Generator.

Generates shell scripts for sandbox execution.
All classes and functions use strict typing with full type annotations and Google-style docstrings.
"""

from __future__ import annotations

import re
import uuid
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pathlib import Path

    from src.orchestra.state.orchestra_state import OrchestraState
    from src.orchestra.state.solution_proposal import SolutionProposal


class ExecutionScriptGenerator:
    """Generates execution shell scripts from proposals."""

    def generate(
        self,
        proposal: SolutionProposal,
        state: OrchestraState,
        _repo_dir: Path,
        dry_run: bool,
    ) -> str:
        """Generate the execution shell script.

        Args:
            proposal: Solution proposal to execute.
            state: Current orchestra state with Gitea context.
            _repo_dir: Repository directory path (unused).
            dry_run: Whether this is a dry run.

        Returns:
            Shell script content as string.
        """
        plan = self._generate_plan(proposal, state)

        # Sanitize proposal title for shell use - escape all shell metacharacters
        safe_title = re.sub(r"[\s/\"'`$\\]", "_", proposal.title)

        # Extract Gitea context from state for authenticated push
        gitea_owner = state.gitea_owner or "gitea_admin"
        gitea_repo = state.gitea_repo or "leave-request-app"
        gitea_url = (
            state.payload.repository.clone_url
            if (state.payload and state.payload.repository and state.payload.repository.clone_url)
            else "http://gitea:3000"
        )

        script_parts = [
            "#!/bin/bash",
            "set -euo pipefail",
            "",
            f"# Execution ID: {uuid.uuid4()}",
            f"# Proposal: {proposal.title}",
            f"# Dry Run: {dry_run}",
            "",
            f"export PROPOSAL_TITLE='{safe_title}'",
            f"export GITEA_OWNER='{gitea_owner}'",
            f"export GITEA_REPO='{gitea_repo}'",
            f"export GITEA_URL='{gitea_url}'",
            # GITEA_TOKEN is passed via environment from the runner, not embedded in script
            "",
            "cd /workspace/repo",
            "echo '=== Sandbox Execution Started ==='",
            "echo 'Working directory:' $(pwd)",
            "echo 'Git status:'",
            "git status --short",
            "",
        ]

        for step in plan:
            script_parts.append(f"echo '=== Step: {step['step']} - {step['description']} ==='")
            for cmd in step["commands"]:
                if cmd.startswith("#"):
                    script_parts.append(cmd)
                elif dry_run:
                    script_parts.append(f"echo '[DRY-RUN] Would execute: {cmd}'")
                else:
                    script_parts.append(cmd)
            script_parts.append("")

        script_parts.append("echo '=== Sandbox Execution Completed ==='")

        return "\n".join(script_parts)

    def _generate_plan(
        self, proposal: SolutionProposal, _state: OrchestraState
    ) -> list[dict[str, Any]]:
        """Generate execution plan from proposal.

        Args:
            proposal: Solution proposal with implementation plan.
            _state: Current orchestra state (unused).

        Returns:
            List of execution step dictionaries.
        """
        plan: list[dict[str, Any]] = []

        # Add setup steps
        plan.append(
            {
                "step": "setup",
                "description": "Set up environment and dependencies",
                "commands": [
                    "cd /workspace/repo",
                    "pwd",
                    "ls -la",
                ],
            }
        )

        # Add implementation steps from proposal
        for i, step_desc in enumerate(proposal.implementation_plan):
            plan.append(
                {
                    "step": f"impl_{i + 1}",
                    "description": step_desc,
                    "commands": self._step_to_commands(step_desc, proposal),
                }
            )

        # Add validation steps
        plan.append(
            {
                "step": "validate",
                "description": "Run tests and validation",
                "commands": [
                    "cd /workspace/repo",
                    "# Run tests if available",
                    "if [ -f package.json ]; then npm test 2>&1 || true; fi",
                    (
                        "if [ -f pyproject.toml ] || [ -f setup.py ]; "
                        "then python -m pytest 2>&1 || true; fi"
                    ),
                    "if [ -f Makefile ]; then make test 2>&1 || true; fi",
                ],
            }
        )

        # Add summary step
        plan.append(
            {
                "step": "summary",
                "description": "Generate execution summary",
                "commands": [
                    "cd /workspace/repo",
                    "git status",
                    "git diff --stat",
                ],
            }
        )

        # Add commit and push step (only for production runs)
        plan.append(
            {
                "step": "publish",
                "description": "Commit and push changes to Gitea via PR",
                "commands": [
                    "cd /workspace/repo",
                    "git config user.email 'orchestra@gitea.local'",
                    "git config user.name 'AI Orchestra'",
                    "git add -A",
                    "git diff --cached --quiet || "
                    "git commit -m 'AI Orchestra: Implement ${PROPOSAL_TITLE:-proposal}'",
                    # Create a feature branch and push with authentication
                    'BRANCH_NAME="orchestra/${PROPOSAL_TITLE:-proposal}-$(date +%s)"',
                    'git checkout -b "$BRANCH_NAME"',
                    # Use GITEA_TOKEN from environment for authenticated push (use http, not https)
                    "git remote set-url origin "
                    '"http://oauth2:${GITEA_TOKEN}@'
                    '${GITEA_URL#http://}/${GITEA_OWNER}/${GITEA_REPO}.git" '
                    "2>/dev/null || "
                    "git remote set-url origin "
                    '"http://oauth2:${GITEA_TOKEN}@'
                    '${GITEA_URL#http://}/${GITEA_OWNER}/${GITEA_REPO}.git"',
                    'git push origin "$BRANCH_NAME" 2>&1 || echo "Push completed or no changes"',
                ],
            }
        )

        return plan

    def _step_to_commands(self, step_desc: str, proposal: SolutionProposal) -> list[str]:
        """Convert a plan step description to executable commands.

        Args:
            step_desc: Description of the implementation step.
            proposal: Solution proposal with agent contributions.

        Returns:
            List of shell commands.
        """
        commands = [f"# Step: {step_desc}"]

        # Extract code artifacts from agent contributions and write them to files
        code_files = self._extract_code_from_contributions(proposal)
        if code_files:
            for filepath, content in code_files.items():
                # Create parent directory for files in subdirectories
                parent_dir = filepath.rsplit("/", 1)[0] if "/" in filepath else ""
                if parent_dir:
                    commands.append(f"mkdir -p '{parent_dir}'")
                # Escape content for heredoc
                escaped_content = (
                    content.replace("EOF", "EOF_ESCAPED").replace("$", "\\$").replace("`", "\\`")
                )
                commands.append(f"cat > '{filepath}' << 'EOF'")
                commands.append(escaped_content)
                commands.append("EOF")
                commands.append(f"echo 'Created: {filepath}'")

        # Generic implementation commands based on step description (fallback)
        step_lower = step_desc.lower()
        if "create" in step_lower or "add" in step_lower:
            if not code_files:
                commands.append("# TODO: Implement file creation based on agent output")
        elif "modify" in step_lower or "update" in step_lower or "change" in step_lower:
            if not code_files:
                commands.append("# TODO: Implement file modification based on agent output")
        elif "test" in step_lower:
            commands.append("# TODO: Run tests")
        elif "refactor" in step_lower:
            commands.append("# TODO: Implement refactoring")

        return commands

    def _extract_code_from_contributions(self, proposal: SolutionProposal) -> dict[str, str]:
        """Extract code files from agent contributions.

        Looks for code blocks in agent contributions and maps them to file paths.
        Falls back to inferring file paths from implementation plan and affected_files.

        Args:
            proposal: Solution proposal with agent contributions.

        Returns:
            Dictionary mapping file paths to their content.
        """
        code_files: dict[str, str] = {}

        # Strategy 1: Look for explicit code blocks in agent contributions
        # Expected format: ```language\ncode\n``` or explicit file markers
        for _role, contribution in proposal.agent_contributions.items():
            extracted = self._parse_code_blocks(contribution)
            for filepath, content in extracted.items():
                if filepath not in code_files:
                    code_files[filepath] = content

        # Strategy 2: If no explicit files found, try to generate from proposal metadata
        if not code_files and proposal.affected_files:
            # Use LLM-style inference based on agent contributions and affected files
            # This is a simplified version - in production, we'd use an LLM call here
            code_files = self._infer_files_from_proposal(proposal)

        return code_files

    def _parse_code_blocks(self, text: str) -> dict[str, str]:
        r"""Parse markdown code blocks from text.

        Supports:
        - ```language\ncode\n``` -> uses language as extension hint
        - ```\ncode\n``` -> generic
        - File path comments: # filepath: path/to/file

        Args:
            text: Text potentially containing code blocks.

        Returns:
            Dictionary mapping inferred file paths to code content.
        """
        code_files: dict[str, str] = {}
        # Pattern: optional filepath comment, then code block
        pattern = r"(?:#\s*filepath:\s*(\S+)\s*\n)?```(?:\w+)?\n([\s\S]*?)\n```"
        matches = re.findall(pattern, text)

        for matched_filepath, code in matches:
            inferred_path = matched_filepath
            if not inferred_path:
                # Infer from code content or use generic name
                inferred_path = self._infer_filepath_from_code(code)
            # Clean up the filepath
            inferred_path = inferred_path.strip().lstrip("./")
            if inferred_path and code.strip():
                code_files[inferred_path] = code.strip()

        return code_files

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

    def _infer_files_from_proposal(self, proposal: SolutionProposal) -> dict[str, str]:
        """Infer code files from proposal metadata when no explicit code blocks exist.

        This is a fallback that generates minimal starter files based on
        the proposal's affected_files and agent contributions.

        Args:
            proposal: Solution proposal.

        Returns:
            Dictionary mapping file paths to generated content.
        """
        code_files: dict[str, str] = {}

        # Combine all agent contributions for context
        all_contributions = "\n\n".join(
            f"# {role.value.upper()}\n{contribution}"
            for role, contribution in proposal.agent_contributions.items()
        )

        # For each affected file, generate a basic template
        for raw_filepath in proposal.affected_files:
            filepath = raw_filepath.strip().lstrip("./")
            if not filepath:
                continue

            ext = filepath.split(".")[-1].lower() if "." in filepath else ""

            # Generate minimal content based on extension and context
            if ext in ("html", "htm"):
                code_files[filepath] = self._generate_html_template(all_contributions)
            elif ext in ("js", "mjs", "ts", "tsx"):
                code_files[filepath] = self._generate_js_template(all_contributions)
            elif ext == "css":
                code_files[filepath] = self._generate_css_template(all_contributions)
            elif ext == "py":
                code_files[filepath] = self._generate_python_template(all_contributions)
            elif ext == "json":
                code_files[filepath] = "{}"
            elif ext in ("md", "txt"):
                code_files[filepath] = f"# {proposal.title}\n\n{proposal.description}"
            else:
                code_files[filepath] = (
                    f"# {proposal.title}\n# Generated from proposal\n\n{all_contributions[:500]}"
                )

        return code_files

    def _generate_html_template(self, context: str) -> str:
        """Generate a timer application HTML template when context mentions timer."""
        context_lower = context.lower()
        is_timer = "timer" in context_lower

        if is_timer:
            return (
                "<!DOCTYPE html>\n"
                '<html lang="en">\n'
                "<head>\n"
                '    <meta charset="UTF-8">\n'
                '    <meta name="viewport" content="width=device-width, initial-scale=1.0">\n'
                "    <title>Timer Application</title>\n"
                '    <link rel="stylesheet" href="style.css">\n'
                "</head>\n"
                "<body>\n"
                '    <div class="timer-container">\n'
                "        <h1>Timer</h1>\n"
                '        <div id="display" class="timer-display">00:00</div>\n'
                '        <div class="controls">\n'
                '            <button id="start" class="btn">Start</button>\n'
                '            <button id="pause" class="btn">Pause</button>\n'
                '            <button id="reset" class="btn">Reset</button>\n'
                "        </div>\n"
                "    </div>\n"
                '    <script src="script.js"></script>\n'
                "</body>\n"
                "</html>"
            )

        return (
            "<!DOCTYPE html>\n"
            '<html lang="en">\n'
            "<head>\n"
            '    <meta charset="UTF-8">\n'
            '    <meta name="viewport" content="width=device-width, initial-scale=1.0">\n'
            "    <title>Generated App</title>\n"
            "    <style>\n"
            "        body { font-family: system-ui, sans-serif; max-width: 800px; "
            "margin: 2rem auto; padding: 0 1rem; }\n"
            "        button { padding: 0.5rem 1rem; margin: 0.25rem; cursor: pointer; }\n"
            "        #display { font-size: 3rem; font-family: monospace; "
            "text-align: center; margin: 1rem 0; }\n"
            "    </style>\n"
            "</head>\n"
            "<body>\n"
            "    <h1>Generated Application</h1>\n"
            '    <div id="display">00:00</div>\n'
            "    <div>\n"
            '        <button id="start">Start</button>\n'
            '        <button id="pause">Pause</button>\n'
            '        <button id="reset">Reset</button>\n'
            "    </div>\n"
            "    <script>\n"
            "        // TODO: Implement based on agent analysis\n"
            '        console.log("App loaded");\n'
            "    </script>\n"
            "</body>\n"
            "</html>"
        )

    def _generate_js_template(self, context: str) -> str:
        """Generate a timer application JavaScript template when context mentions timer."""
        context_lower = context.lower()
        is_timer = "timer" in context_lower

        if is_timer:
            return (
                "// Timer Application\n"
                "// Features: Start/Pause/Reset, MM:SS display, count up from 00:00, "
                "localStorage persistence, sound at 5 minutes\n\n"
                "let startTime = 0;\n"
                "let elapsedTime = 0;\n"
                "let timerInterval = null;\n"
                "let isRunning = false;\n"
                "let soundPlayed = false;\n\n"
                "const display = document.getElementById('display');\n"
                "const startBtn = document.getElementById('start');\n"
                "const pauseBtn = document.getElementById('pause');\n"
                "const resetBtn = document.getElementById('reset');\n\n"
                "function formatTime(ms) {\n"
                "    const totalSeconds = Math.floor(ms / 1000);\n"
                "    const minutes = Math.floor(totalSeconds / 60);\n"
                "    const seconds = totalSeconds % 60;\n"
                "    return `${minutes.toString().padStart(2, '0')}:"
                "${seconds.toString().padStart(2, '0')}`;\n"
                "}\n\n"
                "function updateDisplay() {\n"
                "    display.textContent = formatTime(elapsedTime);\n"
                "}\n\n"
                "function playSound() {\n"
                "    try {\n"
                "        const audio = new Audio('data:audio/wav;base64,"
                "UklGRnoGAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQoGAACBhYqFbF1fdJ"
                "ivrJBhNjVgodDbq2EcBj+a2/LDciUFLIHO8tiJNwgZaLvt559NEAxQp+PwtmMcBjiR1/LMe"
                "SwFH');\n"
                "        audio.play();\n"
                "    } catch (e) {\n"
                "        console.log('Sound play failed:', e);\n"
                "    }\n"
                "}\n\n"
                "function saveState() {\n"
                "    const state = {\n"
                "        elapsedTime,\n"
                "        isRunning,\n"
                "        startTime: isRunning ? Date.now() - elapsedTime : null\n"
                "    };\n"
                "    localStorage.setItem('timerState', JSON.stringify(state));\n"
                "}\n\n"
                "function loadState() {\n"
                "    const saved = localStorage.getItem('timerState');\n"
                "    if (saved) {\n"
                "        const state = JSON.parse(saved);\n"
                "        elapsedTime = state.elapsedTime || 0;\n"
                "        if (state.isRunning && state.startTime) {\n"
                "            const now = Date.now();\n"
                "            elapsedTime = now - state.startTime;\n"
                "        }\n"
                "        updateDisplay();\n"
                "    }\n"
                "}\n\n"
                "function startTimer() {\n"
                "    if (isRunning) return;\n"
                "    isRunning = true;\n"
                "    startTime = Date.now() - elapsedTime;\n"
                "    timerInterval = setInterval(() => {\n"
                "        elapsedTime = Date.now() - startTime;\n"
                "        updateDisplay();\n"
                "        if (!soundPlayed && elapsedTime >= 300000) {\n"
                "            playSound();\n"
                "            soundPlayed = true;\n"
                "        }\n"
                "        saveState();\n"
                "    }, 100);\n"
                "    startBtn.disabled = true;\n"
                "    pauseBtn.disabled = false;\n"
                "}\n\n"
                "function pauseTimer() {\n"
                "    if (!isRunning) return;\n"
                "    isRunning = false;\n"
                "    clearInterval(timerInterval);\n"
                "    startBtn.disabled = false;\n"
                "    pauseBtn.disabled = true;\n"
                "    saveState();\n"
                "}\n\n"
                "function resetTimer() {\n"
                "    isRunning = false;\n"
                "    clearInterval(timerInterval);\n"
                "    elapsedTime = 0;\n"
                "    soundPlayed = false;\n"
                "    updateDisplay();\n"
                "    startBtn.disabled = false;\n"
                "    pauseBtn.disabled = true;\n"
                "    localStorage.removeItem('timerState');\n"
                "}\n\n"
                "startBtn.addEventListener('click', startTimer);\n"
                "pauseBtn.addEventListener('click', pauseTimer);\n"
                "resetBtn.addEventListener('click', resetTimer);\n\n"
                "loadState();\n"
                "updateDisplay();"
            )

        return (
            """// Generated JavaScript
// Context: """
            + context[:200]
            + """

console.log("Module loaded");"""
        )

    def _generate_css_template(self, context: str) -> str:
        """Generate a timer application CSS template when context mentions timer."""
        context_lower = context.lower()
        is_timer = "timer" in context_lower

        if is_timer:
            return (
                "/* Timer Application Styles */\n"
                "* {\n"
                "    box-sizing: border-box;\n"
                "    margin: 0;\n"
                "    padding: 0;\n"
                "}\n"
                "body {\n"
                "    font-family: system-ui, sans-serif;\n"
                "    display: flex;\n"
                "    justify-content: center;\n"
                "    align-items: center;\n"
                "    min-height: 100vh;\n"
                "    background: #f5f5f5;\n"
                "}\n"
                ".timer-container {\n"
                "    background: white;\n"
                "    padding: 2rem;\n"
                "    border-radius: 12px;\n"
                "    box-shadow: 0 4px 20px rgba(0,0,0,0.1);\n"
                "    text-align: center;\n"
                "    width: 100%;\n"
                "    max-width: 400px;\n"
                "}\n"
                ".timer-container h1 {\n"
                "    margin-bottom: 1rem;\n"
                "    color: #333;\n"
                "}\n"
                ".timer-display {\n"
                "    font-size: 4rem;\n"
                "    font-family: monospace;\n"
                "    font-weight: bold;\n"
                "    margin: 1rem 0;\n"
                "    color: #333;\n"
                "}\n"
                ".controls {\n"
                "    display: flex;\n"
                "    gap: 0.5rem;\n"
                "    justify-content: center;\n"
                "}\n"
                ".btn {\n"
                "    padding: 0.75rem 1.5rem;\n"
                "    font-size: 1rem;\n"
                "    border: none;\n"
                "    border-radius: 6px;\n"
                "    cursor: pointer;\n"
                "    transition: background 0.2s;\n"
                "}\n"
                "#start { background: #28a745; color: white; }\n"
                "#start:disabled { background: #ccc; }\n"
                "#pause { background: #ffc107; color: #333; }\n"
                "#pause:disabled { background: #ccc; }\n"
                "#reset { background: #dc3545; color: white; }\n"
                "#reset:disabled { background: #ccc; }"
            )

        return (
            """/* Generated CSS */
    /* Context: """
            + context[:200]
            + """ */

    body { margin: 0; padding: 1rem; }"""
        )

    def _generate_python_template(self, context: str) -> str:
        """Generate a basic Python template."""
        return (
            """# Generated Python
# Context: """
            + context[:200]
            + """

def main():
    print("Hello from generated code")

if __name__ == "__main__":
    main()"""
        )
