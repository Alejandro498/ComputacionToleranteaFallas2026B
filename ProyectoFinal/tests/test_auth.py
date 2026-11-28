"""Unit tests for JWT helpers."""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

os.environ["JWT_SECRET"] = "test-secret"

from shared.auth import create_access_token, decode_token  # noqa: E402


def test_create_and_decode_token():
    token = create_access_token("alice", roles=["user", "admin"])
    payload = decode_token(token)
    assert payload["sub"] == "alice"
    assert "admin" in payload["roles"]
