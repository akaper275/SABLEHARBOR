# Security Policy

## Supported Versions

Security updates and dependency advisory patches are actively maintained for the
public `sable-harbor-env` package (`environments/enterprise/`) on the following release lines:

| Version | Supported |
|---|---|
| `1.1.x` | Yes (current) |
| `1.0.x` | Security fixes only |
| `< 1.0.0` | No (upgrade to `1.1.x`) |

## Reporting a Vulnerability (Coordinated Vulnerability Disclosure)

**Do not open a public GitHub issue for security vulnerabilities, credential leaks,
sandbox escapes, or replay-verification bypasses.**

Report findings privately through **GitHub Private Vulnerability Reporting** on this
repository:

- https://github.com/akaper275/SABLEHARBOR/security/advisories/new

Please include:
1. Affected component (`sable-harbor-env` version, HTTP `/v1`–`/v5`, `sable-mcp`, Helm chart, or Dockerfile).
2. Minimal reproduction steps or proof-of-concept payload.
3. Expected security invariant vs. observed behavior.

### Response & Remediation Targets

| Severity (CVSS v3.1) | Initial Acknowledgement | Triage & Reproduction | Patch / Advisory Target |
|---|---|---|---|
| **Critical** (9.0–10.0) | Within 24 hours | Within 48 hours | Within 7 days |
| **High** (7.0–8.9) | Within 48 hours | Within 5 business days | Within 14 days |
| **Medium** (4.0–6.9) | Within 3 business days | Within 10 business days | Next minor/patch release (<= 30 days) |
| **Low** (0.1–3.9) | Within 5 business days | Best effort | Scheduled release |

## Architecture & Trust Boundaries

1. **Offline, zero-egress simulator core:** `sable-harbor-env` runs entirely in-process
   on synthetic data with no outbound network calls and no dynamic code execution (`eval`,
   shell execution, arbitrary SQL, or arbitrary URL fetching are never exposed to agents).
2. **Single-tenant runtime sidecars (`server.py`, `mcp_server.py`):**
   - HTTP and Streamable HTTP MCP servers are designed to run behind an enterprise
     ingress / OIDC proxy / mTLS service mesh, not as an unfronted multi-tenant SaaS.
   - Manager and MCP bearer tokens must be >= 32 characters, are stored only as SHA-256
     digests, compared in constant time (`hmac.compare_digest`), and are never logged.
   - `sable-mcp serve` enforces request-body size limits, `Host` and `Origin` header
     DNS-rebinding checks (loopback-only by default unless explicitly allowlisted), and
     emits structured JSON security audit logs to stdout.
   - Host administrators and database owners with direct disk/memory access are trusted
     evaluators inside the operator's VPC.
3. **Repository hygiene:** Never commit credentials, personal information, private
   benchmark material, proprietary NAILEX implementation, unrestricted internal databases,
   or unreviewed generated artifacts. Public release artifacts require explicit
   table/column allowlists, unit scoping, direct inspection, safety scanning, manifests,
   and checksums.

## Artifact & Supply-Chain Verification

- **PyPI wheels:** Published via GitHub Actions OIDC Trusted Publishing
  (`.github/workflows/publish-environment-pypi.yml`) with CycloneDX SBOMs, wheel-purity
  verification (confirming zero reserved archive files are bundled), and GitHub Artifact
  Build Provenance attestations (`gh attestation verify`).
- **Container images:** Published to `ghcr.io/akaper275/sable-harbor-env` from
  digest-pinned base images (`.github/workflows/publish-container.yml`), non-root UID
  `10001`, read-only root filesystem compatible, `ALL` Linux capabilities dropped,
  Trivy-scanned, and provenance-attested.
- **Source lineage:** Verify reviewed public source hashes locally with:
  ```bash
  python environments/enterprise/examples/verify_source_audit.py
  python environments/enterprise/examples/verify_whole_company_source_audit.py
  ```
