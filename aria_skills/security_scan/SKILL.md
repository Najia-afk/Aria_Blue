---
name: aria-securityscan
description: "🔒 Security scanning and vulnerability detection for DevSecOps"
metadata: {"aria": {"emoji": "🔒"}}
---

# aria-securityscan

Security scanning and vulnerability detection. Scan files/directories for security issues, check dependencies for known CVEs, and audit Dockerfiles.

## Usage

```tool
security_scan__<function>(<json_args>)
```

## Functions

### scan_file
Scan a single file for security issues.

```tool
security_scan__scan_file({"file_path": "/app/app.py"})
```

### check_dependencies
Check Python dependencies for known vulnerabilities.

```tool
security_scan__check_dependencies({"dependencies": {"requests": "2.31.0"}})
```

