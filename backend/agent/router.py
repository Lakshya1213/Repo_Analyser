"""Deterministic Intent & Policy Router for Level 1 vs Code Modification requests."""

import re

from agent.models import IntentType

_MODIFICATION_PATTERNS = [
    re.compile(r"\b(refactor|rewrite|modify|edit|change|update|rename|delete|remove|fix\s+and\s+commit|add\s+a\s+new\s+endpoint|open\s+a?\s*pr|create\s+pull\s+request|push\s+to)\b", re.IGNORECASE),
]

_IMPACT_PATTERNS = [
    re.compile(r"\b(impact|affect|affected|break|breaks|blast\s*radius|who\s+calls|callers|depend\s+on|depends\s+on|upstream|circular|cycle|cycles)\b", re.IGNORECASE),
]

_TRACE_PATTERNS = [
    re.compile(r"\b(trace|flow|call\s*path|how\s+does\s+.*\s+reach|execution\s+path|bug|error|exception|stack|step\s+by\s+step)\b", re.IGNORECASE),
]


_IMPACT_QUESTION_PATTERNS = [
    re.compile(r"\bwhat\s+if\b", re.IGNORECASE),
    re.compile(
        r"\bwhat\s+(?:happens|breaks|will\s+break|would\s+break|is\s+affected|gets?\s+affected|will\s+(?:be\s+)?(?:affected|effected|impacted)|functions?\s+(?:will|would)\s+(?:be\s+)?(?:affected|effect|effected|impacted|break))\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bwhich\s+(?:files|functions?|methods?|classes|modules?|components?)\b.*\b(?:if|when|affected|effect|impacted|break|depend)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bif\s+(?:i|we)\s+(?:change|modify|edit|update|refactor|remove|delete)\b",
        re.IGNORECASE,
    ),
]


def classify_intent(query: str) -> IntentType:
    """Classify an incoming developer prompt deterministically before LLM execution."""
    q = query.strip()

    # Check read-only impact/hypothetical questions ("what if I change X?") BEFORE mutation verbs
    for pat in _IMPACT_QUESTION_PATTERNS:
        if pat.search(q):
            return "Impact Analysis"

    for pat in _MODIFICATION_PATTERNS:
        if pat.search(q):
            return "Code Modification"

    for pat in _IMPACT_PATTERNS:
        if pat.search(q):
            return "Impact Analysis"

    for pat in _TRACE_PATTERNS:
        if pat.search(q):
            return "Bug/Flow Trace"

    return "Architecture Explanation"
