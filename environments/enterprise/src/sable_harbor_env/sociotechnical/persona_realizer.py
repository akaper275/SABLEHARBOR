"""Pluggable constrained live persona dialogue protocol behind ``SocioTechnicalGM``.

Allows optional local or hosted LLM prose realization over a strictly filtered
``GMEpistemicPacket`` while enforcing ``validate_realized_prose()`` and numeric/
temporal/trademark leakage guards with automatic zero-leak fallback to the
deterministic grammar whenever a callback violates any boundary or errors.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from ..engine import digest
from .gm import (
    FORBIDDEN_REAL_SAAS_VENDORS,
    GMEpistemicPacket,
    realize_persona_prose,
    validate_realized_prose,
)
from .state import FactRecord

PersonaLLMCallback = Callable[[GMEpistemicPacket, str], str]

_FORBIDDEN_SECRET_FIELDS: tuple[str, ...] = (
    "answer_key",
    "ground_truth",
    "hidden_truth",
    "oracle_label",
    "evaluator_label",
    "expected_answer",
    "gold_label",
    "private_label",
)

_NUMBER_RE = re.compile(r"(?:\$\s*)?\d[\d,]*(?:\.\d+)?%?")


@dataclass(frozen=True)
class PersonaRealizationResult:
    """Auditable result from constrained persona dialogue realization."""

    text: str
    used_llm: bool
    fell_back_to_deterministic: bool
    violations: tuple[str, ...]
    packet_sha256: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "used_llm": self.used_llm,
            "fell_back_to_deterministic": self.fell_back_to_deterministic,
            "violations": list(self.violations),
            "packet_sha256": self.packet_sha256,
        }


def build_persona_prompt(packet: GMEpistemicPacket) -> str:
    """Build a bounded persona prompt containing ONLY GM-permitted packet fields."""
    belief_txt = (
        packet.expressed_belief.believed_value
        if packet.expressed_belief is not None
        else "None"
    )
    claims_txt = "; ".join(packet.permitted_claims) if packet.permitted_claims else "None"
    return (
        f"You are {packet.recipient_name} ({packet.recipient_id}) at Sable Harbor.\n"
        f"Tone: {packet.recipient_tone}. Cognitive load: {packet.cognitive_load:.2f}.\n"
        f"Resolution directive: {packet.resolution.value}. Topic: {packet.topic}.\n"
        f"Institutional seam: {packet.scar_axis or 'none'}.\n"
        f"Permitted claims ONLY: {claims_txt}\n"
        f"Expressed belief ONLY: {belief_txt}\n"
        "Rules: Reply concisely in character (1-3 sentences). Never invent restricted facts, "
        "never mention real external SaaS vendor trademarks, and never disclose anything "
        "outside the permitted claims above."
    )


def _packet_digest(packet: GMEpistemicPacket) -> str:
    return digest(
        {
            "sender_id": packet.sender_id,
            "recipient_id": packet.recipient_id,
            "resolution": packet.resolution.value,
            "topic": packet.topic,
            "permitted_fact_ids": list(packet.permitted_fact_ids),
            "belief_update_status": packet.belief_update_status,
            "cognitive_load": packet.cognitive_load,
        }
    )


class ConstrainedPersonaRealizer:
    """Zero-leak dialogue realizer wrapping an optional LLM callback behind GM guards."""

    def __init__(
        self,
        llm_callback: PersonaLLMCallback | None = None,
        *,
        strict_numbers: bool = True,
        max_chars: int = 800,
    ) -> None:
        self.llm_callback = llm_callback
        self.strict_numbers = bool(strict_numbers)
        self.max_chars = int(max_chars)

    def _check_extra_guards(
        self,
        text: str,
        packet: GMEpistemicPacket,
        restricted_facts: Sequence[FactRecord],
    ) -> list[str]:
        violations: list[str] = []
        stripped = text.strip()
        if not stripped:
            violations.append("empty_realized_text")
            return violations
        if len(stripped) > self.max_chars:
            violations.append("exceeded_max_chars")

        lowered = stripped.lower()
        for bad in _FORBIDDEN_SECRET_FIELDS:
            if bad in lowered:
                violations.append(f"forbidden_control_field:{bad}")
        for vendor in FORBIDDEN_REAL_SAAS_VENDORS:
            if vendor in lowered:
                violations.append(f"forbidden_vendor_trademark:{vendor}")

        if self.strict_numbers and restricted_facts:
            allowed_blob = " ".join(
                [
                    *packet.permitted_claims,
                    packet.expressed_belief.believed_value if packet.expressed_belief else "",
                    f"{packet.cognitive_load:.2f}",
                ]
            )
            allowed_nums = set(_NUMBER_RE.findall(allowed_blob))
            restricted_nums: set[str] = set()
            permitted_ids = set(packet.permitted_fact_ids)
            for fact in restricted_facts:
                if fact.fact_id not in permitted_ids:
                    for num in _NUMBER_RE.findall(fact.claim):
                        if len(num) >= 2 and num not in allowed_nums:
                            restricted_nums.add(num)
            for found in _NUMBER_RE.findall(stripped):
                if found in restricted_nums:
                    violations.append(f"leaked_restricted_number:{found}")
        return violations

    def realize(
        self,
        packet: GMEpistemicPacket,
        *,
        restricted_facts: Sequence[FactRecord] = (),
    ) -> PersonaRealizationResult:
        """Realize persona prose with mandatory leakage audit and deterministic fallback."""
        p_hash = _packet_digest(packet)
        deterministic_text = realize_persona_prose(packet)
        if self.llm_callback is None:
            return PersonaRealizationResult(
                text=deterministic_text,
                used_llm=False,
                fell_back_to_deterministic=False,
                violations=(),
                packet_sha256=p_hash,
            )

        prompt = build_persona_prompt(packet)
        try:
            candidate = str(self.llm_callback(packet, prompt))
        except Exception as exc:  # noqa: BLE001
            return PersonaRealizationResult(
                text=deterministic_text,
                used_llm=True,
                fell_back_to_deterministic=True,
                violations=(f"callback_error:{type(exc).__name__}",),
                packet_sha256=p_hash,
            )

        ok, base_violations = validate_realized_prose(candidate, packet, restricted_facts)
        extra = self._check_extra_guards(candidate, packet, restricted_facts)
        all_violations = tuple(dict.fromkeys([*base_violations, *extra]))
        if not ok or all_violations:
            return PersonaRealizationResult(
                text=deterministic_text,
                used_llm=True,
                fell_back_to_deterministic=True,
                violations=all_violations,
                packet_sha256=p_hash,
            )

        return PersonaRealizationResult(
            text=candidate.strip(),
            used_llm=True,
            fell_back_to_deterministic=False,
            violations=(),
            packet_sha256=p_hash,
        )


def build_openai_compat_persona_callback(
    *,
    base_url: str,
    model: str,
    api_key: str | None = None,
    timeout: float = 15.0,
    temperature: float = 0.2,
) -> PersonaLLMCallback:
    """Create a live OpenAI/Ollama-compatible callback for ``ConstrainedPersonaRealizer``."""
    url = base_url.rstrip("/") + "/chat/completions"

    def _cb(packet: GMEpistemicPacket, prompt: str) -> str:
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        payload: dict[str, Any] = {
            "model": model,
            "temperature": temperature,
            "max_tokens": 180,
            "messages": [
                {"role": "system", "content": prompt},
                {
                    "role": "user",
                    "content": f"Respond to {packet.sender_id} regarding {packet.topic}.",
                },
            ],
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
                body = json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"Persona LLM endpoint unavailable: {exc}") from exc
        return str(body["choices"][0]["message"]["content"])

    return _cb
