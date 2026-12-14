---
name: aria-cicd
description: "🔄 CI/CD pipeline management and automation for DevSecOps"
metadata: {"aria": {"emoji": "🔄"}}
---

# aria-cicd

CI/CD pipeline management. Generate GitHub Actions workflows, validate configs, create Dockerfiles, and analyze deployments.

## Usage

```tool
ci_cd__<function>(<json_args>)
```

## Functions

### generate_workflow
Generate a GitHub Actions workflow file.

```tool
ci_cd__generate_workflow({"workflow_type": "deploy"})
```

### validate_workflow
Validate a GitHub Actions workflow file.

```tool
ci_cd__validate_workflow({"workflow_path": ".github/workflows/ci.yml"})
```

### generate_dockerfile
Generate a secure Dockerfile.

```tool
ci_cd__generate_dockerfile({"base_image": "python:3.12-slim"})
```

### analyze_deployment
Analyze a docker-compose deployment configuration.

```tool
ci_cd__analyze_deployment({"compose_file": "docker-compose.yml"})
```
