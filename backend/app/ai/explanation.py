"""
AI explanations grounded in validated evidence (LangGraph).

    START -> route --(no provider / no evidence)--> fallback -> END
               |
               v
            generate -> check --(passed)----------> accept -> END
               ^          |--(failed, retry left)--+
               +----------+--(failed, no retries)--> fallback -> END

The verdict and scores come from the deterministic engines and are passed in
as an authoritative decision. The model only phrases them, citing evidence
ids; ``check_explanation`` rejects anything it cannot tie to that evidence.
On fallback the caller keeps the deterministic explanation.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.ai.prompts import EXPLANATION_SYSTEM, explanation_user_prompt
from app.ai.providers import LLMProvider, LLMResult, ProviderError
from app.ai.schemas import EvidenceRecord, to_wire_schema
from app.ai.tracing import NoopTracer, Tracer

logger = logging.getLogger(__name__)

__all__ = ["ExplanationDraft", "build_evidence_items", "check_explanation",
           "run_explanation_workflow"]

VERDICTS = ("WORTH IT", "CONSIDER", "SKIP")
_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)*")
# Claims ANSME cannot support: it collects no review text.
_UNSUPPORTED_TOPIC_RE = re.compile(
    r"\b(?:reviewers?|customers?\s+(?:say|love|like|report|complain|praise)|"
    r"users?\s+(?:say|love|report|complain)|sentiment|durab(?:le|ility)|"
    r"guarantee[sd]?|best\s+in\s+class|must[- ]buy)\b",
    re.IGNORECASE,
)


class ExplanationSentence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=300)
    evidence_ids: list[str] = Field(min_length=1, max_length=5)


class ExplanationDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sentences: list[ExplanationSentence] = Field(min_length=2, max_length=5)


_WIRE_SCHEMA = to_wire_schema(ExplanationDraft)


def build_evidence_items(record: EvidenceRecord | None,
                         product: dict[str, Any]) -> list[dict[str, Any]]:
    """Numbered facts the explanation may cite (deterministic + validated AI)."""
    items: list[dict[str, Any]] = []

    def add(fact: str, quote: str | None = None) -> None:
        items.append({"id": f"E{len(items) + 1}", "fact": fact[:300],
                      "quote": (quote or "")[:300] or None})

    if product.get("title"):
        add(f"Product: {product['title']}")
    if product.get("price") is not None:
        add(f"Price: {product['price']} {product.get('price_currency') or ''}".strip(),
            product.get("price_raw"))
    if product.get("rating") is not None:
        count = product.get("review_count")
        add(f"Rating: {product['rating']} out of 5"
            + (f" from {count} ratings" if count is not None else ""))
    if record is not None:
        ev = record.evidence
        for spec in ev.specifications[:10]:
            add(f"Specification {spec.name}: {spec.value}", spec.quotes[0].text)
        for feature in ev.features[:8]:
            verb = "states" if feature.polarity == "present" else "explicitly denies"
            add(f"Listing {verb}: {feature.text}", feature.quotes[0].text)
        for req in ev.requirements:
            add(f"Requirement '{req.requirement}': {req.status}",
                req.quotes[0].text if req.quotes else None)
        for item in ev.contradictions[:3]:
            add(f"Contradiction about {item.topic}: {item.description}", item.quotes[0].text)
    return items


def _numbers(text: str) -> set[str]:
    """Numbers in ``text`` in canonical form ("1,299.00" -> "1299", "4.50" -> "4.5")."""
    found: set[str] = set()
    for raw in _NUMBER_RE.findall(text):
        try:
            found.add(f"{float(raw.replace(',', '')):.12g}")
        except ValueError:
            continue
    return found


def check_explanation(draft: ExplanationDraft, items: list[dict[str, Any]],
                      decision: dict[str, Any]) -> list[str]:
    """Return a list of problems; empty means the draft is grounded."""
    by_id = {item["id"]: item for item in items}
    decision_text = " ".join(str(v) for v in decision.values())
    problems: list[str] = []
    verdict = str(decision.get("verdict", "")).upper()
    for index, sentence in enumerate(draft.sentences):
        unknown = [i for i in sentence.evidence_ids if i not in by_id]
        if unknown:
            problems.append(f"sentences[{index}] cites unknown evidence ids {unknown}.")
            continue
        cited = " ".join(f"{by_id[i]['fact']} {by_id[i]['quote'] or ''}"
                         for i in sentence.evidence_ids)
        allowed = _numbers(cited) | _numbers(decision_text)
        extra = sorted(_numbers(sentence.text) - allowed)
        if extra:
            problems.append(f"sentences[{index}] uses numbers not in its evidence: {extra}.")
        upper = sentence.text.upper()
        for label in VERDICTS:
            if label != verdict and re.search(rf"\b{label}\b", upper):
                problems.append(f"sentences[{index}] states verdict {label}, not {verdict}.")
        if _UNSUPPORTED_TOPIC_RE.search(sentence.text):
            problems.append(f"sentences[{index}] makes a review/sentiment/durability claim "
                            "that no collected evidence supports.")
    return problems


class ExplanationState(TypedDict, total=False):
    provider: LLMProvider | None
    tracer: Tracer
    items: list[dict[str, Any]]
    decision: dict[str, Any]
    max_retries: int
    attempt: int
    draft: ExplanationDraft | None
    problems: list[str]
    results: list[LLMResult]
    outcome: Literal["accepted", "fallback"]


def _route(state: ExplanationState) -> str:
    return "generate" if state.get("provider") is not None and state["items"] else "fallback"


async def _generate(state: ExplanationState) -> dict[str, Any]:
    provider = state["provider"]
    assert provider is not None
    attempt = state.get("attempt", 0)
    user = explanation_user_prompt(state["items"], state["decision"])
    if attempt and state.get("problems"):
        user += "\n\nYour previous explanation failed these checks; fix them:\n" + "\n".join(
            f"- {p}" for p in state["problems"])
    with state["tracer"].span("llm.explain", kind="generation",
                              metadata={"attempt": attempt, "model": provider.model}) as span:
        try:
            result = await provider.generate_json(system=EXPLANATION_SYSTEM, user=user,
                                                  schema=_WIRE_SCHEMA, schema_name="explanation")
        except ProviderError as error:
            span.update(level="ERROR", error_code=error.code)
            return {"draft": None, "problems": [f"provider:{error.code}"],
                    "attempt": state.get("max_retries", 0) + 1}
        span.update(usage_details={"input": result.input_tokens, "output": result.output_tokens})
    try:
        draft = ExplanationDraft.model_validate(result.data)
        problems: list[str] = []
    except ValidationError as error:
        draft, problems = None, [str(e["msg"]) for e in error.errors()][:10]
    return {"draft": draft, "problems": problems, "attempt": attempt + 1,
            "results": [*state.get("results", []), result]}


def _check(state: ExplanationState) -> dict[str, Any]:
    draft = state.get("draft")
    if draft is None:
        return {}
    with state["tracer"].span("validate.explanation", kind="evaluator") as span:
        problems = check_explanation(draft, state["items"], state["decision"])
        span.update(passed=not problems, problems=len(problems))
    return {"problems": problems}


def _route_after_check(state: ExplanationState) -> str:
    if state.get("draft") is not None and not state.get("problems"):
        return "accept"
    if state.get("attempt", 0) <= state.get("max_retries", 0):
        return "generate"
    return "fallback"


def _build():
    graph = StateGraph(ExplanationState)
    graph.add_node("generate", _generate)
    graph.add_node("check", _check)
    graph.add_node("accept", lambda state: {"outcome": "accepted"})
    graph.add_node("fallback", lambda state: {"outcome": "fallback"})
    graph.add_conditional_edges(START, _route, {"generate": "generate", "fallback": "fallback"})
    graph.add_edge("generate", "check")
    graph.add_conditional_edges("check", _route_after_check,
                                {"accept": "accept", "generate": "generate",
                                 "fallback": "fallback"})
    graph.add_edge("accept", END)
    graph.add_edge("fallback", END)
    return graph.compile()


EXPLANATION_GRAPH = _build()


async def run_explanation_workflow(
    *, provider: LLMProvider | None, record: EvidenceRecord | None,
    product: dict[str, Any], decision: dict[str, Any], max_retries: int = 1,
    tracer: Tracer | None = None,
) -> dict[str, Any] | None:
    """Return ``{"text", "sentences", "model"}`` or ``None`` (use the deterministic text)."""
    items = build_evidence_items(record, product)
    final = await EXPLANATION_GRAPH.ainvoke({
        "provider": provider, "tracer": tracer or NoopTracer(), "items": items,
        "decision": decision, "max_retries": max_retries, "attempt": 0, "results": [],
    })
    if final["outcome"] != "accepted":
        return None
    draft: ExplanationDraft = final["draft"]
    by_id = {item["id"]: item for item in items}
    return {
        "text": " ".join(s.text for s in draft.sentences),
        "sentences": [
            {"text": s.text, "evidence": [by_id[i] for i in s.evidence_ids]}
            for s in draft.sentences
        ],
        "model": final["results"][-1].model,
        "attempts": len(final["results"]),
    }
