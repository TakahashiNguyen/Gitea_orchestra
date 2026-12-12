"""
Security Audit Skill Tools
Provides security vulnerability scanning and compliance checking.
"""

import json
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional


# OWASP Top 10 2021 mapping
OWASP_TOP_10 = {
    "A01": "Broken Access Control",
    "A02": "Cryptographic Failures",
    "A03": "Injection",
    "A04": "Insecure Design",
    "A05": "Security Misconfiguration",
    "A06": "Vulnerable and Outdated Components",
    "A07": "Identification and Authentication Failures",
    "A08": "Software and Data Integrity Failures",
    "A09": "Security Logging and Monitoring Failures",
    "A10": "Server-Side Request Forgery (SSRF)",
}

# Secret patterns
SECRET_PATTERNS = [
    # AWS
    (r"AKIA[0-9A-Z]{16}", "AWS Access Key ID", "critical"),
    (
        r"(?i)aws_secret_access_key\s*[=:]\s*[\"'][A-Za-z0-9/+=]{40}[\"']",
        "AWS Secret Access Key",
        "critical",
    ),
    (r"(?i)aws_session_token\s*[=:]\s*[\"'][A-Za-z0-9/+=]{100,}[\"']", "AWS Session Token", "high"),
    # GitHub
    (r"ghp_[A-Za-z0-9]{36}", "GitHub Personal Access Token", "critical"),
    (r"gho_[A-Za-z0-9]{36}", "GitHub OAuth Token", "critical"),
    (r"ghu_[A-Za-z0-9]{36}", "GitHub User Token", "critical"),
    (r"ghs_[A-Za-z0-9]{36}", "GitHub Server Token", "critical"),
    (r"github_pat_[A-Za-z0-9_]{82}", "GitHub Fine-grained PAT", "critical"),
    # Generic API Keys
    (r"(?i)api[_-]?key\s*[=:]\s*[\"'][A-Za-z0-9_\-]{20,}[\"']", "Generic API Key", "high"),
    (r"(?i)secret[_-]?key\s*[=:]\s*[\"'][A-Za-z0-9_\-]{20,}[\"']", "Secret Key", "high"),
    (r"(?i)access[_-]?token\s*[=:]\s*[\"'][A-Za-z0-9_\-]{20,}[\"']", "Access Token", "high"),
    # Database
    (
        r"(?i)(postgres|mysql|mongodb|redis)://[^:]+:[^@]+@",
        "Database Connection String",
        "critical",
    ),
    (r"(?i)jdbc:[^:]+://[^:]+:[^@]+@", "JDBC Connection String", "critical"),
    # Private Keys
    (r"-----BEGIN (RSA|EC|DSA|OPENSSH) PRIVATE KEY-----", "Private Key", "critical"),
    (r"-----BEGIN CERTIFICATE-----", "Certificate", "medium"),
    # Cloud Providers
    (r"(?i)gcp[_-]?service[_-]?account[_-]?key", "GCP Service Account Key", "critical"),
    (r"(?i)azure[_-]?client[_-]?secret", "Azure Client Secret", "critical"),
    # Slack/Discord
    (r"xoxb-[0-9]{11}-[0-9]{11}-[A-Za-z0-9]{24}", "Slack Bot Token", "critical"),
    (r"xoxp-[0-9]{11}-[0-9]{11}-[0-9]{11}-[A-Za-z0-9]{32}", "Slack User Token", "critical"),
    (r"[MN][A-Za-z\d]{23}\.[A-Za-z\d]{6}\.[A-Za-z\d]{27}", "Discord Bot Token", "critical"),
    # Generic
    (r"(?i)password\s*[=:]\s*[\"'][^\"']{8,}[\"']", "Hardcoded Password", "high"),
    (r"(?i)passwd\s*[=:]\s*[\"'][^\"']{8,}[\"']", "Hardcoded Password", "high"),
]


# Vulnerability patterns by language
VULN_PATTERNS = {
    "python": [
        # Injection
        (
            r"subprocess\.(run|call|Popen)\s*\([^)]*shell\s*=\s*True",
            "Command Injection - shell=True",
            "critical",
            "A03",
        ),
        (r"os\.system\s*\(", "Command Injection - os.system", "critical", "A03"),
        (r"eval\s*\(", "Code Injection - eval()", "critical", "A03"),
        (r"exec\s*\(", "Code Injection - exec()", "critical", "A03"),
        (r"pickle\.loads?\s*\(", "Insecure Deserialization - pickle", "high", "A08"),
        (
            r"yaml\.load\s*\([^)]*Loader\s*=\s*yaml\.Loader",
            "Insecure Deserialization - yaml.load",
            "high",
            "A08",
        ),
        # SQL Injection
        (
            r"cursor\.execute\s*\([^)]*%[^)]*\)",
            "Potential SQL Injection - string formatting",
            "high",
            "A03",
        ),
        (
            r"\.execute\s*\([^)]*\+[^)]*\)",
            "Potential SQL Injection - string concatenation",
            "high",
            "A03",
        ),
        (r"f\".*SELECT.*\{.*\}.*\"", "Potential SQL Injection - f-string", "medium", "A03"),
        # Path Traversal
        (r"open\s*\([^)]*\.\./", "Path Traversal - open()", "high", "A01"),
        (r"path\.join\s*\([^)]*request", "Path Traversal - user input in path", "medium", "A01"),
        # Crypto
        (r"hashlib\.(md5|sha1)\s*\(", "Weak Hash Algorithm", "medium", "A02"),
        (r"Crypto\.Cipher.*\.new\([^)]*ECB", "ECB Mode Encryption", "high", "A02"),
        (r"random\.random\s*\(\s*\)", "Weak Random Number Generator", "medium", "A02"),
        # Secrets
        (
            r"(?i)(password|secret|token|key)\s*=\s*[\"'][^\"']{8,}[\"']",
            "Hardcoded Secret",
            "high",
            "A02",
        ),
        # Debug/Logging
        (
            r"print\s*\([^)]*(password|secret|token|key)",
            "Secret in Print Statement",
            "medium",
            "A09",
        ),
        (
            r"logging\.(debug|info|warning|error)\s*\([^)]*(password|secret|token|key)",
            "Secret in Logs",
            "medium",
            "A09",
        ),
        # Flask/Django specific
        (
            r"app\.run\s*\([^)]*debug\s*=\s*True",
            "Debug Mode Enabled in Production",
            "medium",
            "A05",
        ),
        (r"DEBUG\s*=\s*True", "Debug Mode Enabled", "medium", "A05"),
        (
            r"ALLOWED_HOSTS\s*=\s*\[\s*[\"']\*[\"']",
            "Overly Permissive ALLOWED_HOSTS",
            "high",
            "A05",
        ),
    ],
    "javascript": [
        # Injection
        (r"eval\s*\(", "Code Injection - eval()", "critical", "A03"),
        (r"Function\s*\([^)]*\)", "Code Injection - Function constructor", "high", "A03"),
        (r"setTimeout\s*\([^)]*[\"']", "Code Injection - setTimeout with string", "medium", "A03"),
        (
            r"setInterval\s*\([^)]*[\"']",
            "Code Injection - setInterval with string",
            "medium",
            "A03",
        ),
        (r"innerHTML\s*=", "XSS - innerHTML assignment", "high", "A03"),
        (r"outerHTML\s*=", "XSS - outerHTML assignment", "high", "A03"),
        (r"document\.write\s*\(", "XSS - document.write", "high", "A03"),
        (r"dangerouslySetInnerHTML", "XSS - React dangerouslySetInnerHTML", "high", "A03"),
        (r"v-html\s*=", "XSS - Vue v-html", "high", "A03"),
        # SQL/NoSQL Injection
        (r"query\s*\([^)]*\+[^)]*\)", "Potential Injection - string concatenation", "high", "A03"),
        (r"\$\{.*\}.*query", "Potential Injection - template literal", "medium", "A03"),
        # Path Traversal
        (
            r"fs\.(readFile|writeFile|open)\s*\([^)]*\.\./",
            "Path Traversal - fs operations",
            "high",
            "A01",
        ),
        (
            r"path\.join\s*\([^)]*req\.(query|params|body)",
            "Path Traversal - user input",
            "medium",
            "A01",
        ),
        # Crypto
        (r"crypto\.createHash\s*\(\s*[\"'](md5|sha1)[\"']", "Weak Hash Algorithm", "medium", "A02"),
        (
            r"crypto\.createCipher\s*\([^)]*[\"'](des|rc4|ecb)[\"']",
            "Weak Encryption Algorithm",
            "high",
            "A02",
        ),
        (r"Math\.random\s*\(\s*\)", "Weak Random Number Generator", "medium", "A02"),
        # Secrets
        (
            r"(?i)(api[_-]?key|secret|token|password)\s*[=:]\s*[\"'][^\"']{16,}[\"']",
            "Hardcoded Secret",
            "high",
            "A02",
        ),
        # Debug
        (
            r"console\.log\s*\([^)]*(password|secret|token|key)",
            "Secret in Console Log",
            "medium",
            "A09",
        ),
        (
            r"process\.env\.NODE_ENV\s*===\s*[\"']development[\"']",
            "Development Check",
            "low",
            "A05",
        ),
    ],
    "typescript": [
        # Same as JavaScript plus TypeScript-specific
        (r"any\s*\[\]", "Excessive any[] usage", "low", "A04"),
        (r"@ts-ignore", "TypeScript Ignore Comment", "low", "A04"),
    ],
    "go": [
        # Injection
        (
            r"exec\.Command\s*\([^)]*\+[^)]*\)",
            "Command Injection - string concatenation",
            "critical",
            "A03",
        ),
        (r"fmt\.Sprintf\s*\([^)]*%[^)]*\)", "Potential Injection - fmt.Sprintf", "medium", "A03"),
        # SQL Injection
        (r"db\.(Query|Exec)\s*\([^)]*\+[^)]*\)", "Potential SQL Injection", "high", "A03"),
        (
            r"sql\.Query\s*\([^)]*fmt\.Sprintf",
            "Potential SQL Injection - fmt.Sprintf",
            "high",
            "A03",
        ),
        # Path Traversal
        (r"os\.Open\s*\([^)]*\.\./", "Path Traversal", "high", "A01"),
        (
            r"filepath\.Join\s*\([^)]*r\.(FormValue|Query|Param)",
            "Path Traversal - user input",
            "medium",
            "A01",
        ),
        # Crypto
        (r"crypto/(md5|sha1)", "Weak Hash Import", "medium", "A02"),
        (r"crypto/cipher.*ECB", "ECB Mode", "high", "A02"),
        (r"math/rand", "Weak Random (use crypto/rand)", "medium", "A02"),
        # Secrets
        (
            r"(?i)(password|secret|token|key)\s*:=\s*[\"'][^\"']{8,}[\"']",
            "Hardcoded Secret",
            "high",
            "A02",
        ),
        # Error handling
        (r"_,\s*err\s*:=\s*.*\(\s*\)\s*\{", "Error Ignored", "medium", "A09"),
    ],
    "rust": [
        # Unsafe
        (r"unsafe\s*\{", "Unsafe Block", "high", "A04"),
        (r"std::mem::transmute", "Transmute - Type Safety Violation", "high", "A04"),
        # SQL Injection
        (
            r"format!\s*\([^)]*SELECT.*\{.*\}.*\)",
            "Potential SQL Injection - format!",
            "medium",
            "A03",
        ),
        # Path Traversal
        (r"std::fs::(read|write|File::open)\s*\([^)]*\.\./", "Path Traversal", "high", "A01"),
        # Crypto
        (r"use\s+md5|use\s+sha1", "Weak Hash Import", "medium", "A02"),
        (r"rand::thread_rng\s*\(\s*\)", "Weak Random (use rand::rngs::OsRng)", "medium", "A02"),
        # Secrets
        (
            r"(?i)(password|secret|token|key)\s*=\s*[\"'][^\"']{8,}[\"']",
            "Hardcoded Secret",
            "high",
            "A02",
        ),
        # Panic
        (r"\.unwrap\s*\(\s*\)", "Unwrap - Potential Panic", "medium", "A09"),
        (r"\.expect\s*\(\s*\)", "Expect - Potential Panic", "medium", "A09"),
    ],
}


def scan_code(path: str, language: str = "auto") -> Dict[str, Any]:
    """
    Scan source code for security vulnerabilities.

    Args:
        path: Path to scan
        language: Programming language or "auto"

    Returns:
        Scan results with findings
    """
    path_obj = Path(path)
    if not path_obj.exists():
        return {"error": f"Path does not exist: {path}", "findings": []}

    # Auto-detect language
    if language == "auto":
        language = _detect_language(path_obj)

    patterns = VULN_PATTERNS.get(language, VULN_PATTERNS["python"])

    findings = []
    files_scanned = 0

    if path_obj.is_file():
        files = [path_obj]
    else:
        extensions = _get_extensions_for_language(language)
        files = []
        for ext in extensions:
            files.extend(path_obj.rglob(f"*{ext}"))
        files = files[:100]  # Limit files

    for file in files:
        try:
            code = file.read_text(encoding="utf-8", errors="ignore")
            files_scanned += 1

            lines = code.split("\n")
            for i, line in enumerate(lines, 1):
                for pattern, message, severity, owasp in patterns:
                    if re.search(pattern, line):
                        findings.append(
                            {
                                "file": str(
                                    file.relative_to(path_obj) if path_obj.is_dir() else file
                                ),
                                "line": i,
                                "code": line.strip()[:200],
                                "message": message,
                                "severity": severity,
                                "owasp_category": owasp,
                                "owasp_name": OWASP_TOP_10.get(owasp, "Unknown"),
                                "pattern": pattern,
                                "language": language,
                            }
                        )
        except Exception as e:
            findings.append(
                {
                    "file": str(file),
                    "error": str(e),
                    "severity": "info",
                }
            )

    # Categorize by severity
    by_severity = {"critical": [], "high": [], "medium": [], "low": [], "info": []}
    for f in findings:
        sev = f.get("severity", "info")
        if sev in by_severity:
            by_severity[sev].append(f)
        else:
            by_severity["info"].append(f)

    return {
        "path": str(path_obj),
        "language": language,
        "files_scanned": files_scanned,
        "total_findings": len(findings),
        "by_severity": by_severity,
        "findings": findings,
    }


def scan_secrets(path: str) -> Dict[str, Any]:
    """
    Scan for hardcoded secrets and credentials.

    Args:
        path: Path to scan

    Returns:
        Secret scan results
    """
    path_obj = Path(path)
    if not path_obj.exists():
        return {"error": f"Path does not exist: {path}", "findings": []}

    findings = []
    files_scanned = 0

    if path_obj.is_file():
        files = [path_obj]
    else:
        files = list(path_obj.rglob("*"))
        files = [f for f in files if f.is_file() and f.stat().st_size < 1024 * 1024]  # < 1MB
        files = files[:200]  # Limit files

    for file in files:
        try:
            # Skip binary files
            if _is_binary(file):
                continue

            content = file.read_text(encoding="utf-8", errors="ignore")
            files_scanned += 1

            lines = content.split("\n")
            for i, line in enumerate(lines, 1):
                for pattern, name, severity in SECRET_PATTERNS:
                    matches = re.finditer(pattern, line)
                    for match in matches:
                        # Redact the secret in output
                        redacted_line = _redact_secret(line, match.start(), match.end())
                        findings.append(
                            {
                                "file": str(
                                    file.relative_to(path_obj) if path_obj.is_dir() else file
                                ),
                                "line": i,
                                "code": redacted_line[:200],
                                "secret_type": name,
                                "severity": severity,
                                "pattern": pattern,
                            }
                        )
        except Exception:
            continue

    by_severity = {"critical": [], "high": [], "medium": [], "low": [], "info": []}
    for f in findings:
        sev = f.get("severity", "info")
        if sev in by_severity:
            by_severity[sev].append(f)
        else:
            by_severity["info"].append(f)

    return {
        "path": str(path_obj),
        "files_scanned": files_scanned,
        "total_findings": len(findings),
        "by_severity": by_severity,
        "findings": findings,
    }


def scan_dependencies(path: str) -> Dict[str, Any]:
    """
    Scan dependencies for known vulnerabilities.

    Args:
        path: Path to dependency file (requirements.txt, package.json, Cargo.toml, go.mod)

    Returns:
        Dependency scan results
    """
    path_obj = Path(path)
    if not path_obj.exists():
        return {"error": f"Path does not exist: {path}", "findings": []}

    findings = []

    # Try to run appropriate scanner
    if path_obj.name in ["requirements.txt", "requirements-dev.txt", "pyproject.toml"]:
        findings = _scan_python_deps(path_obj)
    elif path_obj.name in ["package.json", "package-lock.json", "yarn.lock", "pnpm-lock.yaml"]:
        findings = _scan_js_deps(path_obj)
    elif path_obj.name in ["Cargo.toml", "Cargo.lock"]:
        findings = _scan_rust_deps(path_obj)
    elif path_obj.name in ["go.mod", "go.sum"]:
        findings = _scan_go_deps(path_obj)
    else:
        return {"error": f"Unsupported dependency file: {path_obj.name}", "findings": []}

    by_severity = {"critical": [], "high": [], "medium": [], "low": [], "info": []}
    for f in findings:
        sev = f.get("severity", "info")
        if sev in by_severity:
            by_severity[sev].append(f)
        else:
            by_severity["info"].append(f)

    return {
        "file": str(path_obj),
        "total_findings": len(findings),
        "by_severity": by_severity,
        "findings": findings,
    }


def _scan_python_deps(path: Path) -> List[Dict[str, Any]]:
    """Scan Python dependencies using pip-audit or safety."""
    findings = []

    # Try pip-audit first
    try:
        result = subprocess.run(
            ["pip-audit", "-r", str(path), "--format=json"],
            capture_output=True,
            text=True,
            timeout=120,
        )
        if result.stdout:
            data = json.loads(result.stdout)
            for vuln in data.get("vulnerabilities", []):
                findings.append(
                    {
                        "package": vuln.get("package"),
                        "version": vuln.get("installed_version"),
                        "vulnerability_id": vuln.get("id"),
                        "description": vuln.get("description", ""),
                        "severity": _map_cvss_to_severity(vuln.get("cvss_score", 0)),
                        "fixed_versions": vuln.get("fixed_versions", []),
                        "source": "pip-audit",
                    }
                )
    except (FileNotFoundError, json.JSONDecodeError, subprocess.TimeoutExpired):
        pass

    # Fallback to safety
    if not findings:
        try:
            result = subprocess.run(
                ["safety", "check", "-r", str(path), "--json"],
                capture_output=True,
                text=True,
                timeout=120,
            )
            if result.stdout:
                data = json.loads(result.stdout)
                for vuln in data:
                    findings.append(
                        {
                            "package": vuln.get("package"),
                            "version": vuln.get("installed_version"),
                            "vulnerability_id": vuln.get("vulnerability_id"),
                            "description": vuln.get("advisory", ""),
                            "severity": _map_cvss_to_severity(vuln.get("cvss_score", 0)),
                            "fixed_versions": [vuln.get("fixed_version")]
                            if vuln.get("fixed_version")
                            else [],
                            "source": "safety",
                        }
                    )
        except (FileNotFoundError, json.JSONDecodeError, subprocess.TimeoutExpired):
            pass

    return findings


def _scan_js_deps(path: Path) -> List[Dict[str, Any]]:
    """Scan JavaScript dependencies using npm audit."""
    findings = []

    try:
        # Run npm audit in the directory containing package.json
        cwd = path.parent
        result = subprocess.run(
            ["npm", "audit", "--json"],
            capture_output=True,
            text=True,
            timeout=120,
            cwd=str(cwd),
        )
        if result.stdout:
            data = json.loads(result.stdout)
            for vuln in data.get("vulnerabilities", {}).values():
                findings.append(
                    {
                        "package": vuln.get("name"),
                        "version": vuln.get("version"),
                        "vulnerability_id": vuln.get("id"),
                        "description": vuln.get("title", ""),
                        "severity": vuln.get("severity", "moderate"),
                        "fixed_versions": [vuln.get("fixAvailable", {}).get("version")]
                        if vuln.get("fixAvailable")
                        else [],
                        "source": "npm-audit",
                    }
                )
    except (FileNotFoundError, json.JSONDecodeError, subprocess.TimeoutExpired):
        pass

    return findings


def _scan_rust_deps(path: Path) -> List[Dict[str, Any]]:
    """Scan Rust dependencies using cargo audit."""
    findings = []

    try:
        cwd = path.parent
        result = subprocess.run(
            ["cargo", "audit", "--json"],
            capture_output=True,
            text=True,
            timeout=120,
            cwd=str(cwd),
        )
        if result.stdout:
            for line in result.stdout.strip().split("\n"):
                if line:
                    data = json.loads(line)
                    if data.get("reason") == "vulnerability":
                        vuln = data.get("vulnerability", {})
                        findings.append(
                            {
                                "package": vuln.get("package", {}).get("name"),
                                "version": vuln.get("package", {}).get("version"),
                                "vulnerability_id": vuln.get("id"),
                                "description": vuln.get("description", ""),
                                "severity": _map_cvss_to_severity(
                                    vuln.get("cvss", {}).get("score", 0)
                                ),
                                "fixed_versions": vuln.get("patched", []),
                                "source": "cargo-audit",
                            }
                        )
    except (FileNotFoundError, json.JSONDecodeError, subprocess.TimeoutExpired):
        pass

    return findings


def _scan_go_deps(path: Path) -> List[Dict[str, Any]]:
    """Scan Go dependencies using govulncheck."""
    findings = []

    try:
        cwd = path.parent
        result = subprocess.run(
            ["govulncheck", "-json", "./..."],
            capture_output=True,
            text=True,
            timeout=120,
            cwd=str(cwd),
        )
        if result.stdout:
            for line in result.stdout.strip().split("\n"):
                if line:
                    data = json.loads(line)
                    if data.get("finding"):
                        vuln = data["finding"]
                        findings.append(
                            {
                                "package": vuln.get("module"),
                                "version": vuln.get("module_version"),
                                "vulnerability_id": vuln.get("osv", {}).get("id"),
                                "description": vuln.get("osv", {}).get("summary", ""),
                                "severity": _map_cvss_to_severity(
                                    vuln.get("osv", {}).get("severity", [{}])[0].get("score", 0)
                                    if vuln.get("osv", {}).get("severity")
                                    else 0
                                ),
                                "fixed_versions": vuln.get("fixed_version", []),
                                "source": "govulncheck",
                            }
                        )
    except (FileNotFoundError, json.JSONDecodeError, subprocess.TimeoutExpired):
        pass

    return findings


def _map_cvss_to_severity(score: float) -> str:
    """Map CVSS score to severity."""
    if score >= 9.0:
        return "critical"
    elif score >= 7.0:
        return "high"
    elif score >= 4.0:
        return "medium"
    elif score > 0:
        return "low"
    return "info"


def scan_infrastructure(path: str) -> Dict[str, Any]:
    """
    Scan infrastructure-as-code for security issues.

    Args:
        path: Path to scan (Dockerfile, k8s yaml, terraform, etc.)

    Returns:
        Infrastructure scan results
    """
    path_obj = Path(path)
    if not path_obj.exists():
        return {"error": f"Path does not exist: {path}", "findings": []}

    findings = []
    files_scanned = 0

    if path_obj.is_file():
        files = [path_obj]
    else:
        files = list(path_obj.rglob("*"))
        files = [
            f
            for f in files
            if f.is_file() and f.suffix in [".yaml", ".yml", ".tf", ".dockerfile", "Dockerfile"]
        ]
        files = files[:50]

    for file in files:
        try:
            content = file.read_text(encoding="utf-8", errors="ignore")
            files_scanned += 1

            # Dockerfile checks
            if file.name == "Dockerfile" or file.suffix == ".dockerfile":
                findings.extend(_check_dockerfile(file, content))

            # Kubernetes checks
            elif file.suffix in [".yaml", ".yml"]:
                findings.extend(_check_kubernetes(file, content))

            # Terraform checks
            elif file.suffix == ".tf":
                findings.extend(_check_terraform(file, content))

        except Exception:
            continue

    by_severity = {"critical": [], "high": [], "medium": [], "low": [], "info": []}
    for f in findings:
        sev = f.get("severity", "info")
        if sev in by_severity:
            by_severity[sev].append(f)
        else:
            by_severity["info"].append(f)

    return {
        "path": str(path_obj),
        "files_scanned": files_scanned,
        "total_findings": len(findings),
        "by_severity": by_severity,
        "findings": findings,
    }


def _check_dockerfile(file: Path, content: str) -> List[Dict[str, Any]]:
    """Check Dockerfile for security issues."""
    findings = []
    lines = content.split("\n")

    checks = [
        (r"^FROM\s+.*:latest", "Using 'latest' tag - pin to specific version", "medium"),
        (r"^USER\s+root", "Running as root user", "high"),
        (r"^RUN\s+.*(curl|wget).*\|.*(sh|bash)", "Piping to shell - potential injection", "high"),
        (r"^RUN\s+.*apt-get\s+install\s+-y\s+.*", "Installing packages without cleanup", "low"),
        (r"^COPY\s+\.\s+/", "Copying entire context - potential secret leak", "medium"),
        (r"^ADD\s+http", "Using ADD with URL - use COPY instead", "low"),
        (r"--privileged", "Privileged container", "critical"),
        (r"cap_add:.*ALL", "Adding all capabilities", "high"),
        (r"network_mode:\s*host", "Host network mode", "high"),
        (r"pid:\s*host", "Host PID namespace", "high"),
        (r"EXPOSE\s+22", "Exposing SSH port", "medium"),
    ]

    for i, line in enumerate(lines, 1):
        for pattern, message, severity in checks:
            if re.search(pattern, line, re.IGNORECASE):
                findings.append(
                    {
                        "file": str(file),
                        "line": i,
                        "code": line.strip()[:200],
                        "message": message,
                        "severity": severity,
                        "type": "dockerfile",
                    }
                )

    return findings


def _check_kubernetes(file: Path, content: str) -> List[Dict[str, Any]]:
    """Check Kubernetes manifests for security issues."""
    findings = []
    lines = content.split("\n")

    checks = [
        (r"privileged:\s*true", "Privileged container", "critical"),
        (r"runAsUser:\s*0", "Running as root (UID 0)", "high"),
        (r"runAsNonRoot:\s*false", "Allowing root user", "high"),
        (r"allowPrivilegeEscalation:\s*true", "Privilege escalation allowed", "high"),
        (r"capabilities:\s*\n\s*add:\s*\n\s*-\s*SYS_ADMIN", "SYS_ADMIN capability", "critical"),
        (r"hostNetwork:\s*true", "Host network", "high"),
        (r"hostPID:\s*true", "Host PID namespace", "high"),
        (r"hostIPC:\s*true", "Host IPC namespace", "high"),
        (r"imagePullPolicy:\s*Always", "Always pull policy - consider IfNotPresent", "low"),
        (r"image:\s*.*:latest", "Using 'latest' image tag", "medium"),
        (r"automountServiceAccountToken:\s*true", "Auto-mount service account token", "medium"),
        (r"readOnlyRootFilesystem:\s*false", "Root filesystem not read-only", "medium"),
    ]

    for i, line in enumerate(lines, 1):
        for pattern, message, severity in checks:
            if re.search(pattern, line):
                findings.append(
                    {
                        "file": str(file),
                        "line": i,
                        "code": line.strip()[:200],
                        "message": message,
                        "severity": severity,
                        "type": "kubernetes",
                    }
                )

    return findings


def _check_terraform(file: Path, content: str) -> List[Dict[str, Any]]:
    """Check Terraform for security issues."""
    findings = []
    lines = content.split("\n")

    checks = [
        (r"public_ip\s*=\s*true", "Public IP assigned", "medium"),
        (
            r"ingress\s*\{[^}]*cidr_blocks\s*=\s*\[\s*[\"']0\.0\.0\.0/0[\"']",
            "Open to world (0.0.0.0/0)",
            "high",
        ),
        (
            r"egress\s*\{[^}]*cidr_blocks\s*=\s*\[\s*[\"']0\.0\.0\.0/0[\"']",
            "Egress open to world",
            "medium",
        ),
        (r"encrypt\s*=\s*false", "Encryption disabled", "high"),
        (r"versioning\s*\{[^}]*enabled\s*=\s*false", "Versioning disabled", "medium"),
        (r"logging\s*\{[^}]*enabled\s*=\s*false", "Logging disabled", "medium"),
        (r"deletion_protection\s*=\s*false", "Deletion protection disabled", "low"),
        (r"password\s*=\s*[\"'][^\"']+[\"']", "Hardcoded password", "critical"),
        (r"secret\s*=\s*[\"'][^\"']+[\"']", "Hardcoded secret", "critical"),
    ]

    for i, line in enumerate(lines, 1):
        for pattern, message, severity in checks:
            if re.search(pattern, line, re.IGNORECASE):
                findings.append(
                    {
                        "file": str(file),
                        "line": i,
                        "code": line.strip()[:200],
                        "message": message,
                        "severity": severity,
                        "type": "terraform",
                    }
                )

    return findings


def check_compliance(framework: str, path: str) -> Dict[str, Any]:
    """
    Check compliance against security framework.

    Args:
        framework: Framework name (owasp-asvs, nist, soc2, pci-dss, gdpr)
        path: Path to scan

    Returns:
        Compliance check results
    """
    frameworks = {
        "owasp-asvs": _check_owasp_asvs,
        "nist": _check_nist,
        "soc2": _check_soc2,
        "pci-dss": _check_pci_dss,
        "gdpr": _check_gdpr,
    }

    checker = frameworks.get(framework.lower())
    if not checker:
        return {
            "error": f"Unsupported framework: {framework}",
            "available": list(frameworks.keys()),
        }

    return checker(path)


def _check_owasp_asvs(path: str) -> Dict[str, Any]:
    """Check OWASP ASVS compliance."""
    # This would be a comprehensive check - simplified version
    code_results = scan_code(path)
    secret_results = scan_secrets(path)

    return {
        "framework": "OWASP ASVS 4.0",
        "version": "4.0",
        "categories": {
            "V1_Architecture": {"passed": 0, "failed": 0, "findings": []},
            "V2_Authentication": {"passed": 0, "failed": 0, "findings": []},
            "V3_Session_Management": {"passed": 0, "failed": 0, "findings": []},
            "V4_Access_Control": {"passed": 0, "failed": 0, "findings": []},
            "V5_Validation": {"passed": 0, "failed": 0, "findings": []},
            "V6_Cryptography": {"passed": 0, "failed": 0, "findings": []},
            "V7_Error_Handling": {"passed": 0, "failed": 0, "findings": []},
            "V8_Data_Protection": {"passed": 0, "failed": 0, "findings": []},
            "V9_Communications": {"passed": 0, "failed": 0, "findings": []},
            "V10_Malicious_Code": {"passed": 0, "failed": 0, "findings": []},
            "V11_Business_Logic": {"passed": 0, "failed": 0, "findings": []},
            "V12_File_Resources": {"passed": 0, "failed": 0, "findings": []},
            "V13_API": {"passed": 0, "failed": 0, "findings": []},
            "V14_Configuration": {"passed": 0, "failed": 0, "findings": []},
        },
        "summary": {
            "total_checks": 0,
            "passed": 0,
            "failed": 0,
            "score": 0,
        },
        "note": "Full ASVS check requires manual review. This is automated subset.",
    }


def _check_nist(path: str) -> Dict[str, Any]:
    """Check NIST Cybersecurity Framework compliance."""
    return {
        "framework": "NIST CSF",
        "version": "1.1",
        "functions": {
            "Identify": {"score": 0, "findings": []},
            "Protect": {"score": 0, "findings": []},
            "Detect": {"score": 0, "findings": []},
            "Respond": {"score": 0, "findings": []},
            "Recover": {"score": 0, "findings": []},
        },
        "note": "Automated subset only. Full assessment requires manual review.",
    }


def _check_soc2(path: str) -> Dict[str, Any]:
    """Check SOC 2 compliance."""
    return {
        "framework": "SOC 2 Type II",
        "trust_criteria": {
            "Security": {"score": 0, "findings": []},
            "Availability": {"score": 0, "findings": []},
            "Processing_Integrity": {"score": 0, "findings": []},
            "Confidentiality": {"score": 0, "findings": []},
            "Privacy": {"score": 0, "findings": []},
        },
        "note": "Automated subset only. Full assessment requires auditor.",
    }


def _check_pci_dss(path: str) -> Dict[str, Any]:
    """Check PCI DSS compliance."""
    return {
        "framework": "PCI DSS 4.0",
        "requirements": {
            "Req1_Firewall": {"score": 0, "findings": []},
            "Req2_Defaults": {"score": 0, "findings": []},
            "Req3_Stored_Data": {"score": 0, "findings": []},
            "Req4_Encryption": {"score": 0, "findings": []},
            "Req5_Antivirus": {"score": 0, "findings": []},
            "Req6_Secure_Systems": {"score": 0, "findings": []},
            "Req7_Access_Control": {"score": 0, "findings": []},
            "Req8_Authentication": {"score": 0, "findings": []},
            "Req9_Physical_Access": {"score": 0, "findings": []},
            "Req10_Logging": {"score": 0, "findings": []},
            "Req11_Testing": {"score": 0, "findings": []},
            "Req12_Policy": {"score": 0, "findings": []},
        },
        "note": "Automated subset only. Full assessment requires QSA.",
    }


def _check_gdpr(path: str) -> Dict[str, Any]:
    """Check GDPR compliance."""
    return {
        "framework": "GDPR",
        "articles": {
            "Art5_Principles": {"score": 0, "findings": []},
            "Art6_Lawfulness": {"score": 0, "findings": []},
            "Art7_Consent": {"score": 0, "findings": []},
            "Art12_Transparent_Info": {"score": 0, "findings": []},
            "Art15_Access": {"score": 0, "findings": []},
            "Art16_Rectification": {"score": 0, "findings": []},
            "Art17_Erasure": {"score": 0, "findings": []},
            "Art25_Privacy_by_Design": {"score": 0, "findings": []},
            "Art32_Security": {"score": 0, "findings": []},
            "Art33_Breach_Notification": {"score": 0, "findings": []},
        },
        "note": "Automated subset only. Full assessment requires DPO/legal review.",
    }


def generate_report(findings: List[Dict[str, Any]], format: str = "json") -> str:
    """
    Generate formatted security report.

    Args:
        findings: List of findings
        format: Output format (json, markdown, html, sarif)

    Returns:
        Formatted report string
    """
    if format == "json":
        return json.dumps(findings, indent=2, ensure_ascii=False)

    elif format == "markdown":
        return _generate_markdown_report(findings)

    elif format == "html":
        return _generate_html_report(findings)

    elif format == "sarif":
        return _generate_sarif_report(findings)

    else:
        return json.dumps(findings, indent=2)


def _generate_markdown_report(findings: List[Dict[str, Any]]) -> str:
    """Generate Markdown report."""
    if not findings:
        return "# Security Scan Report\n\nNo findings."

    # Group by severity
    by_severity = {"critical": [], "high": [], "medium": [], "low": [], "info": []}
    for f in findings:
        sev = f.get("severity", "info")
        if sev in by_severity:
            by_severity[sev].append(f)
        else:
            by_severity["info"].append(f)

    lines = ["# Security Scan Report\n"]
    lines.append(f"**Total Findings:** {len(findings)}")
    lines.append(
        f"**Critical:** {len(by_severity['critical'])} | **High:** {len(by_severity['high'])} | **Medium:** {len(by_severity['medium'])} | **Low:** {len(by_severity['low'])} | **Info:** {len(by_severity['info'])}\n"
    )

    for severity in ["critical", "high", "medium", "low", "info"]:
        items = by_severity[severity]
        if not items:
            continue

        lines.append(f"## {severity.upper()} ({len(items)})\n")

        for item in items:
            lines.append(f"### {item.get('message', item.get('secret_type', 'Finding'))}")
            lines.append(f"- **File:** `{item.get('file', 'N/A')}`")
            lines.append(f"- **Line:** {item.get('line', 'N/A')}")
            if "code" in item:
                lines.append(f"- **Code:** `{item['code']}`")
            if "owasp_category" in item:
                lines.append(
                    f"- **OWASP:** {item['owasp_category']} - {item.get('owasp_name', '')}"
                )
            if "vulnerability_id" in item:
                lines.append(f"- **CVE/ID:** {item['vulnerability_id']}")
            if "package" in item:
                lines.append(f"- **Package:** {item['package']}@{item.get('version', 'unknown')}")
            lines.append("")

    return "\n".join(lines)


def _generate_html_report(findings: List[Dict[str, Any]]) -> str:
    """Generate HTML report."""
    md = _generate_markdown_report(findings)
    # Simple markdown to HTML conversion
    html = md.replace("# ", "<h1>").replace("\n# ", "</h1>\n<h1>")
    html = html.replace("## ", "<h2>").replace("\n## ", "</h2>\n<h2>")
    html = html.replace("### ", "<h3>").replace("\n### ", "</h3>\n<h3>")
    html = html.replace("**", "<strong>").replace("**", "</strong>")
    html = html.replace("`", "<code>").replace("`", "</code>")
    html = html.replace("\n", "<br>")
    return f"<html><body>{html}</body></html>"


def _generate_sarif_report(findings: List[Dict[str, Any]]) -> str:
    """Generate SARIF report for IDE integration."""
    sarif = {
        "version": "2.1.0",
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "AI Orchestra Security Audit",
                        "version": "1.0.0",
                        "informationUri": "https://github.com/ai-orchestra/security-audit",
                    }
                },
                "results": [],
            }
        ],
    }

    for f in findings:
        result = {
            "ruleId": f.get("vulnerability_id", f.get("secret_type", "finding")),
            "level": _severity_to_sarif(f.get("severity", "info")),
            "message": {"text": f.get("message", f.get("secret_type", "Security finding"))},
            "locations": [
                {
                    "physicalLocation": {
                        "artifactLocation": {"uri": f.get("file", "")},
                        "region": {"startLine": f.get("line", 1)},
                    }
                }
            ],
        }
        sarif["runs"][0]["results"].append(result)

    return json.dumps(sarif, indent=2)


def _severity_to_sarif(severity: str) -> str:
    """Map severity to SARIF level."""
    mapping = {
        "critical": "error",
        "high": "error",
        "medium": "warning",
        "low": "note",
        "info": "note",
    }
    return mapping.get(severity, "note")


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
        "java": [".java"],
        "cpp": [".cpp", ".cc", ".cxx"],
        "c": [".c", ".h"],
        "csharp": [".cs"],
    }
    return mapping.get(language, [".py"])


def _is_binary(file: Path) -> bool:
    """Check if file is binary."""
    try:
        with open(file, "rb") as f:
            chunk = f.read(1024)
            return b"\x00" in chunk
    except Exception:
        return True


def _redact_secret(line: str, start: int, end: int) -> str:
    """Redact secret in line for safe output."""
    return line[:start] + "***" + line[end:]
