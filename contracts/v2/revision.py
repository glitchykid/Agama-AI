"""Fingerprint the modeling interface used in archived evidence."""

from hashlib import sha256
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
TOOL_VERSION = sha256(
    b"".join(
        (_ROOT / name).read_bytes().replace(b"\r\n", b"\n")
        for name in ("contracts/v1/contract.py", "contracts/v2/agent_contract.py", "contracts/v2/quality.py")
    )
).hexdigest()
