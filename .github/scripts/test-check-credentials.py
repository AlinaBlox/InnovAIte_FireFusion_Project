"""Regression checks for the credential baseline (synthetic values only)."""
import runpy
from pathlib import Path

findings = runpy.run_path(str(Path(__file__).with_name("check-credentials.py")))["findings"]

for unsafe in (
    'POSTGRES_PASSWORD="example-hardcoded-value"',
    'password="single-literal"',
    'password="${ENV_PASSWORD:-unsafe-default}"',
    "password='$ENV_PASSWORD'",
    'AWS_SECRET_ACCESS_KEY=example_static_key',
    'API_KEY="hardcoded-example"',
    '-----BEGIN PRIVATE KEY-----',
):
    assert findings(unsafe), unsafe

for safe in (
    'POSTGRES_PASSWORD="$FIREFUSION_POSTGRES_PASSWORD"',
    'password="${ENV_PASSWORD}"',
    'password="${ENV_PASSWORD:-}"',
    'password="$(openssl rand -hex 16)"',
    '--from-literal=admin-password="$GRAFANA_ADMIN_PASSWORD"',
    "password=",
):
    assert not findings(safe), safe

print("Credential baseline regression checks passed.")
