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

### scan_directory
Scan a directory recursively for security issues.

```tool
# (no registered tool "security_scan__scan_directory" - callable names are in `tools` returned by skill_guide__read)
```

### check_dependencies
Check Python dependencies for known vulnerabilities.

```tool
security_scan__check_dependencies({"dependencies": {"requests": "2.31.0"}})
```

### audit_docker
Audit a Dockerfile for security best practices.

```tool
# (no registered tool "security_scan__audit_docker" - callable names are in `tools` returned by skill_guide__read)
```
