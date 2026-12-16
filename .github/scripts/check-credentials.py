"""Check tracked backend and infrastructure files for obvious committed credentials.

This is a small baseline, not a replacement for a dedicated secret scanner.
Report locations, never matching secret values.
"""
import re
import subprocess
from pathlib import Path

KEY_MARKER = re.compile(r"BEGIN (?:[A-Z]+ )?PRIVATE KEY|AKIA[0-9A-Z]{16}")
ASSIGNMENT = re.compile(
    r"(?:AWS_SECRET_ACCESS_KEY|client_secret|private_key|password)\s*=\s*",
    re.IGNORECASE,
)
API_ASSIGNMENT = re.compile(r"api_key\s*=\s*", re.IGNORECASE)
REFERENCE = re.compile(r"\$(?:[A-Za-z_]\w*|\{[A-Za-z_]\w*(?::-\s*|:\?[^}]+|\?[^}]+)?\})")
RANDOM = re.compile(r"\$\(openssl rand -hex [1-9]\d*\)")


def findings(line: str, check_api_key: bool = True) -> bool:
    if KEY_MARKER.search(line):
        return True
    matches = list(ASSIGNMENT.finditer(line))
    if check_api_key:
        matches.extend(API_ASSIGNMENT.finditer(line))
    for match in matches:
        tail = line[match.end():].strip()
        if not tail or tail.startswith("#"):
            continue
        if tail[0] in "\"'":
            quote = tail[0]
            end = tail.find(quote, 1)
            if end < 0:
                return True
            value = tail[1:end]
            # Single quotes do not expand shell variables.
            if quote == '"' and (REFERENCE.fullmatch(value) or RANDOM.fullmatch(value)):
                continue
        else:
            value = tail.split()[0].rstrip(",;")
            if REFERENCE.fullmatch(value) or RANDOM.fullmatch(value):
                continue
        # Empty assignments have no credential material.
        if value:
            return True
    return False


def main() -> int:
    names = subprocess.check_output(
        ["git", "ls-files", "-z", "backend", "infrastructure"]
    ).decode().split("\0")
    failures = 0
    for name in filter(None, names):
        path = Path(name)
        if not path.is_file() or path.is_symlink():
            continue
        # Credential assignments are text; don't print binary model contents.
        data = path.read_bytes()
        if b"\x00" in data:
            continue
        for number, line in enumerate(data.decode("utf-8", errors="replace").splitlines(), 1):
            if findings(line, check_api_key=name == 'infrastructure/scripts/deploy-azure-demo.sh'):
                print(f"{name}:{number}: potential committed credential")
                failures += 1
    print(f"Credential scan found {failures} potential assignment(s).")
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
