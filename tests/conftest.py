"""Shared pytest setup: tests never call the real Gemini API and never depend on .env.

Why: no key in CI, free-tier rate limits, and LLM answers are not deterministic.
- get_client() always fails, so llm mode falls back to rules unless a test
  installs a fake client.
- The dialogue manager runs in rules mode, even if .env says NLU_MODE=llm.
"""
from dataclasses import replace

import pytest

from vaxassist.dm import policy
from vaxassist.nlu import llm_parser


def _no_network_client():
    """Stand-in for llm_parser.get_client() that refuses to create a real client."""
    raise RuntimeError("real Gemini client is disabled in tests")


@pytest.fixture(autouse=True)
def block_real_llm(monkeypatch):
    """Replace get_client() and pin the dialogue manager to rules mode for every test."""
    monkeypatch.setattr(llm_parser, "get_client", _no_network_client)
    monkeypatch.setattr(policy, "SETTINGS", replace(policy.SETTINGS, nlu_mode="rules"))
