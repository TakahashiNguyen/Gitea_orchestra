"""
Code Review Skill Tools
Provides automated code review capabilities.
"""

import json
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional


def run_linter(language: str, path: str) -> Dict[str, Any]:
    """
    Run appropriate linter for the given language.

    Args:
        language: Programming language (python, javascript, typescript, go, rust)
        path: Path to code directory or file

    Returns:
        Dict with issues found, categorized by severity
    """
    path_obj = Path(path)
    if not path_obj.exists():
        return {"error": f"Path does not exist: {path}", "issues": []}

    linters = {
        "python": ["ruff", "check", "--output-format=json"],
        "javascript": ["eslint", "-f", "json"],
        "typescript": ["eslint", "-f", "json"],
        "go": ["golangci-lint", "run", "--out-format=json"],
        "rust": ["cargo", "clippy", "--message-format=json"],
    }

    if language not in linters:
        return {"error": f"Unsupported language: {language}", "issues": []}

    cmd = linters[language] + [str(path_obj)]

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=120,
            cwd=str(path_obj.parent) if path_obj.is_file() else str(path_obj),
        )

        issues = []
        if result.stdout:
            try:
                # Parse JSON output based on linter
                if language in ["python", "javascript", "typescript"]:
                    data = json.loads(result.stdout)
                    if isinstance(data, list):
                        for item in data:
                            if isinstance(item, dict) and "messages" in item:
                                issues.extend(item["messages"])
                            elif isinstance(item, dict):
                                issues.append(item)
                    elif isinstance(data, dict) and "messages" in data:
                        issues.extend(data["messages"])
                elif language == "go":
                    data = json.loads(result.stdout)
                    if isinstance(data, dict) and "Issues" in data:
                        issues.extend(data["Issues"])
                elif language == "rust":
                    for line in result.stdout.strip().split("\n"):
                        if line:
                            data = json.loads(line)
                            if data.get("reason") == "compiler-message":
                                issues.append(data["message"])
            except json.JSONDecodeError:
                # Fallback: parse as text
                issues = [
                    {"message": line, "raw": True}
                    for line in result.stdout.strip().split("\n")
                    if line
                ]

        # Categorize by severity
        categorized = {"error": [], "warning": [], "info": []}
        for issue in issues:
            severity = _normalize_severity(issue.get("severity", issue.get("level", "warning")))
            categorized[severity].append(issue)

        return {
            "language": language,
            "path": str(path_obj),
            "exit_code": result.returncode,
            "issues": categorized,
            "total_issues": len(issues),
        }

    except subprocess.TimeoutExpired:
        return {"error": "Linter timed out", "issues": []}
    except FileNotFoundError:
        return {"error": f"Linter not found for {language}", "issues": []}
    except Exception as e:
        return {"error": str(e), "issues": []}


def _normalize_severity(severity: str) -> str:
    """Normalize severity to error/warning/info."""
    severity = severity.lower()
    if severity in ["error", "fatal", "critical"]:
        return "error"
    elif severity in ["warn", "warning"]:
        return "warning"
    else:
        return "info"


def check_security_patterns(code: str) -> List[Dict[str, Any]]:
    """
    Scan code for common security anti-patterns.

    Args:
        code: Source code to analyze

    Returns:
        List of security issues found
    """
    issues = []
    lines = code.split("\n")

    # Security patterns to check
    patterns = [
        # SQL Injection
        (
            r"(?i)(execute|query|cursor\.execute)\s*\(\s*[\"'].*%.*[\"']",
            "Potential SQL injection - use parameterized queries",
        ),
        (r"(?i)(SELECT|INSERT|UPDATE|DELETE).*\+.*[\"']", "String concatenation in SQL query"),
        # Command Injection
        (r"(?i)(subprocess|os\.system|popen|exec)\s*\([^)]*\+", "Potential command injection"),
        (r"(?i)shell\s*=\s*True", "Shell=True with user input is dangerous"),
        # Path Traversal
        (r"(?i)open\s*\([^)]*\.\./", "Potential path traversal"),
        (r"(?i)path\.join\s*\([^)]*user", "User input in path.join"),
        # Hardcoded Secrets
        (
            r"(?i)(password|secret|api_key|token|private_key)\s*=\s*[\"'][^\"']{8,}[\"']",
            "Potential hardcoded secret",
        ),
        (
            r"(?i)(aws_access_key|aws_secret_key|github_token)\s*=\s*[\"']",
            "Potential cloud credential",
        ),
        # Weak Crypto
        (r"(?i)(md5|sha1)\s*\(", "Weak hash algorithm (MD5/SHA1)"),
        (r"(?i)ECB\s*mode", "ECB mode is insecure"),
        (r"(?i)Random\s*\(\s*\)", "Insecure random number generation"),
        # XSS
        (r"(?i)innerHTML\s*=", "Potential XSS - innerHTML assignment"),
        (r"(?i)dangerouslySetInnerHTML", "React XSS risk"),
        (r"(?i)v-html\s*=", "Vue XSS risk"),
        # Insecure Deserialization
        (r"(?i)pickle\.loads?", "Insecure deserialization (pickle)"),
        (r"(?i)yaml\.load\s*\([^)]*Loader\s*=\s*yaml\.Loader", "Unsafe YAML loading"),
        (r"(?i)eval\s*\(", "Code execution via eval"),
        (r"(?i)exec\s*\(", "Code execution via exec"),
        # Information Exposure
        (r"(?i)print\s*\([^)]*(password|secret|token|key)", "Potential secret logging"),
        (r"(?i)console\.log\s*\([^)]*(password|secret|token|key)", "Potential secret logging"),
        # Weak Permissions
        (r"(?i)chmod\s+777", "Overly permissive file permissions"),
        (r"(?i)0o777", "Overly permissive file permissions (octal)"),
    ]

    for i, line in enumerate(lines, 1):
        for pattern, message in patterns:
            if re.search(pattern, line):
                issues.append(
                    {
                        "line": i,
                        "code": line.strip(),
                        "pattern": pattern,
                        "message": message,
                        "severity": "high"
                        if any(
                            kw in message.lower()
                            for kw in [
                                "injection",
                                "secret",
                                "credential",
                                "eval",
                                "exec",
                                "os.getenv",
                                "os.environ",
                                "dotenv",
                                "process.env",
                            ]
                        )
                        else "medium",
                    }
                )

    return issues


def analyze_complexity(code: str) -> Dict[str, Any]:
    """
    Analyze cyclomatic complexity and cognitive complexity.

    Args:
        code: Source code to analyze

    Returns:
        Complexity metrics and recommendations
    """
    lines = code.split("\n")

    # Simple complexity heuristics
    cyclomatic = 1  # Base complexity
    cognitive = 0
    nesting = 0
    max_nesting = 0

    # Keywords that increase complexity
    complexity_keywords = [
        "if",
        "elif",
        "else",
        "for",
        "while",
        "try",
        "except",
        "finally",
        "with",
        "match",
        "case",
        "and",
        "or",
        "not",
        "?",
        "||",
        "&&",
        "switch",
        "catch",
        "when",
        "guard",
        "assert",
    ]

    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        # Count complexity keywords
        for kw in complexity_keywords:
            # Simple word boundary check
            if re.search(rf"\b{re.escape(kw)}\b", stripped):
                cyclomatic += 1
                cognitive += 1

        # Track nesting
        indent = len(line) - len(line.lstrip())
        current_nesting = indent // 4  # Assume 4 spaces per level
        if current_nesting > nesting:
            nesting = current_nesting
            max_nesting = max(max_nesting, nesting)
        elif current_nesting < nesting:
            nesting = current_nesting

        # Cognitive complexity increases with nesting
        if nesting > 0:
            cognitive += nesting

    # Determine rating
    if cyclomatic <= 10:
        rating = "low"
    elif cyclomatic <= 20:
        rating = "moderate"
    elif cyclomatic <= 50:
        rating = "high"
    else:
        rating = "very_high"

    recommendations = []
    if cyclomatic > 20:
        recommendations.append("Consider breaking down into smaller functions")
    if max_nesting > 4:
        recommendations.append("Reduce nesting depth (max 4 levels recommended)")
    if cognitive > 30:
        recommendations.append("High cognitive complexity - simplify logic")

    return {
        "cyclomatic_complexity": cyclomatic,
        "cognitive_complexity": cognitive,
        "max_nesting_depth": max_nesting,
        "rating": rating,
        "recommendations": recommendations,
        "lines_of_code": len([l for l in lines if l.strip() and not l.strip().startswith("#")]),
    }


def check_documentation(code: str, language: str) -> Dict[str, Any]:
    """
    Check for adequate documentation coverage.

    Args:
        code: Source code to analyze
        language: Programming language

    Returns:
        Documentation coverage report
    """
    lines = code.split("\n")

    # Patterns for function/class definitions
    patterns = {
        "python": {
            "function": r"^\s*def\s+(\w+)",
            "class": r"^\s*class\s+(\w+)",
            "docstring": r'^\s*["\']{3}',
        },
        "javascript": {
            "function": r"^\s*(function\s+\w+|const\s+\w+\s*=\s*(async\s+)?\(|async\s+function\s+\w+)",
            "class": r"^\s*class\s+\w+",
            "docstring": r"^\s*/\*\*",
        },
        "typescript": {
            "function": r"^\s*(function\s+\w+|const\s+\w+\s*:\s*.*\s*=\s*(async\s+)?\(|async\s+function\s+\w+)",
            "class": r"^\s*class\s+\w+",
            "docstring": r"^\s*/\*\*",
        },
        "go": {
            "function": r"^\s*func\s+(\(\w+\s+\w+\)\s+)?(\w+)",
            "class": "",  # Go doesn't have classes
            "docstring": r"^\s*//\s+\w+",
        },
        "rust": {
            "function": r"^\s*(pub\s+)?(async\s+)?fn\s+\w+",
            "class": r"^\s*(pub\s+)?(struct|enum|trait)\s+\w+",
            "docstring": r"^\s*///",
        },
    }

    lang_patterns = patterns.get(language, patterns["python"])

    total_functions = 0
    documented_functions = 0
    total_classes = 0
    documented_classes = 0

    i = 0
    while i < len(lines):
        line = lines[i]

        # Check for function
        func_match = re.search(lang_patterns["function"], line)
        if func_match:
            total_functions += 1
            # Look for docstring before function
            j = i - 1
            while j >= 0 and not lines[j].strip():
                j -= 1
            if j >= 0 and re.search(lang_patterns["docstring"], lines[j]):
                documented_functions += 1

        # Check for class
        if lang_patterns["class"]:
            class_match = re.search(lang_patterns["class"], line)
            if class_match:
                total_classes += 1
                j = i - 1
                while j >= 0 and not lines[j].strip():
                    j -= 1
                if j >= 0 and re.search(lang_patterns["docstring"], lines[j]):
                    documented_classes += 1

        i += 1

    total_items = total_functions + total_classes
    documented_items = documented_functions + documented_classes
    coverage = (documented_items / total_items * 100) if total_items > 0 else 100

    return {
        "language": language,
        "total_functions": total_functions,
        "documented_functions": documented_functions,
        "total_classes": total_classes,
        "documented_classes": documented_classes,
        "total_items": total_items,
        "documented_items": documented_items,
        "coverage_percent": round(coverage, 1),
        "rating": "excellent"
        if coverage >= 90
        else "good"
        if coverage >= 70
        else "fair"
        if coverage >= 50
        else "poor",
        "recommendations": ["Add docstrings to all public functions and classes"]
        if coverage < 70
        else [],
    }


def run_full_review(path: str, language: str = "auto") -> Dict[str, Any]:
    """
    Run a comprehensive code review on a path.

    Args:
        path: Path to review
        language: Language or "auto" to detect

    Returns:
        Complete review results
    """
    path_obj = Path(path)

    # Auto-detect language if needed
    if language == "auto":
        language = _detect_language(path_obj)

    results = {
        "path": str(path_obj),
        "language": language,
        "linter": run_linter(language, str(path_obj)),
        "security": [],
        "complexity": {},
        "documentation": {},
    }

    # If it's a file, analyze it directly
    if path_obj.is_file():
        code = path_obj.read_text(encoding="utf-8", errors="ignore")
        results["security"] = check_security_patterns(code)
        results["complexity"] = analyze_complexity(code)
        results["documentation"] = check_documentation(code, language)
    else:
        # For directories, analyze a sample of files
        extensions = _get_extensions_for_language(language)
        files = list(path_obj.rglob(f"*{extensions[0]}"))[:20]  # Limit to 20 files

        all_security = []
        all_complexity = {
            "cyclomatic_complexity": 0,
            "cognitive_complexity": 0,
            "max_nesting_depth": 0,
        }
        all_docs = {"total_items": 0, "documented_items": 0}

        for file in files:
            try:
                code = file.read_text(encoding="utf-8", errors="ignore")
                all_security.extend(check_security_patterns(code))
                complexity = analyze_complexity(code)
                all_complexity["cyclomatic_complexity"] += complexity["cyclomatic_complexity"]
                all_complexity["cognitive_complexity"] += complexity["cognitive_complexity"]
                all_complexity["max_nesting_depth"] = max(
                    all_complexity["max_nesting_depth"], complexity["max_nesting_depth"]
                )
                docs = check_documentation(code, language)
                all_docs["total_items"] += docs["total_items"]
                all_docs["documented_items"] += docs["documented_items"]
            except Exception:
                continue

        results["security"] = all_security
        results["complexity"] = all_complexity
        if all_docs["total_items"] > 0:
            results["documentation"] = {
                "coverage_percent": round(
                    all_docs["documented_items"] / all_docs["total_items"] * 100, 1
                ),
                "total_items": all_docs["total_items"],
                "documented_items": all_docs["documented_items"],
            }

    return results


def _detect_language(path: Path) -> str:
    """Detect primary language from file extensions."""
    extensions = {
        ".py": "python",
        ".js": "javascript",
        ".jsx": "javascript",
        ".ts": "typescript",
        ".tsx": "typescript",
        ".go": "go",
        ".rs": "rust",
        ".java": "java",
        ".cpp": "cpp",
        ".c": "c",
        ".cs": "csharp",
    }

    if path.is_file():
        return extensions.get(path.suffix, "python")

    # Count files by extension
    counts = {}
    for ext, lang in extensions.items():
        counts[lang] = len(list(path.rglob(f"*{ext}")))

    return max(counts, key=counts.get) if any(counts.values()) else "python"


def _get_extensions_for_language(language: str) -> List[str]:
    """Get file extensions for a language."""
    mapping = {
        "python": [".py"],
        "javascript": [".js", ".jsx"],
        "typescript": [".ts", ".tsx"],
        "go": [".go"],
        "rust": [".rs"],
    }
    return mapping.get(language, [".py"])
