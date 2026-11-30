# Security Policy

## Supported Versions

Only the latest `main` branch of `Mark-LVII-Jarvis` is supported with security updates.

## Reporting a Vulnerability

If you discover a security vulnerability (e.g., command injection, unsafe file access, credential exposure, or privilege escalation):

1. **Do not** open a public GitHub issue.
2. Report it privately via GitHub Security Advisories or contact the maintainer directly.
3. Include steps to reproduce, affected files, and potential impact.

## Security Model & Known Risks

- **Local Execution**: Jarvis executes desktop automation, shell commands, and browser actions. Always review `actions/` and `plugins/` before enabling untrusted plugins.
- **API Keys**: Store all credentials in `config/api_keys.json` (gitignored). Never hardcode keys in source files.
- **Offline / Uncensored Models**: When running local uncensored models, safety guardrails are reduced. Use confirmation gates (`core/confirm.py`) for destructive or shell-executing tools.
