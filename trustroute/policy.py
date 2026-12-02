"""Server-owned application identities and provider permissions."""
import hashlib
import hmac
import os
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Policy:
    local: bool
    hosted: bool


POLICIES = {
    "public_support": Policy(local=True, hosted=True),
    "confidential_operations": Policy(local=True, hosted=False),
}


class PolicyBlocked(Exception):
    pass


def load_verifiers():
    return {
        name: os.environ.get(f"TRUSTROUTE_{name.upper()}_SHA256", "")
        for name in POLICIES
    }


def authenticate(key, verifiers):
    if not key or len(key) > 256:
        return None
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
    matches = [
        name for name, verifier in verifiers.items()
        if re.fullmatch(r"[a-f0-9]{64}", verifier)
        and hmac.compare_digest(digest, verifier)
    ]
    return POLICIES.get(matches[0]) if len(matches) == 1 else None
