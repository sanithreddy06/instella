"""Synthetic regression benchmark for P3. Run with python -m scripts.benchmark_grounded_generation."""
import json
import math
from dataclasses import dataclass
from statistics import median
from unittest.mock import patch

import httpx

from app.core.config import settings
from app.services.grounded_generation import answer_from_evidence

QUESTION = "What is the prismcove permit deadline?"
PRIMARY = "The prismcove permit deadline is 12 days."
LATER = "The prismcove permit deadline is 18 days."
TUESDAY = "The prismcove permit deadline falls on Tuesday."
FRIDAY = "The prismcove permit deadline falls on Friday."


def claim(answer, ref="E1"):
    return {"answer": answer, "evidence_ids": [ref]}


def select(*claims, status="supported"):
    return {"status": status, "claims": list(claims)}


@dataclass(frozen=True)
class Case:
    question: str
    texts: tuple[str, ...]
    mock: dict | str | None
    outcome: str
    expected: dict[int, str]
    approved: bool = True


CASES = [
    Case(QUESTION, (PRIMARY,), select(claim(PRIMARY)), "supported", {1: PRIMARY}),
    Case(QUESTION, ("The prismcove permit deadline is printed on the receipt.", PRIMARY),
         select(claim(PRIMARY, "E2")), "supported", {2: PRIMARY}),
    Case(QUESTION, (PRIMARY,), select(claim(PRIMARY, "E9")), "insufficient", {}),
    Case(QUESTION, (PRIMARY,), select(claim("The prismcove permit deadline is 40 days.")), "insufficient", {}),
    Case(QUESTION, (f"{PRIMARY} This deadline only applies to the spring cohort.",), select(claim(PRIMARY)),
         "insufficient", {}),
    Case(QUESTION, (PRIMARY,), select(status="insufficient"), "insufficient", {}),
    Case("What is the quartzbarge dock code?", (PRIMARY,), None, "insufficient", {}),
    Case(QUESTION, (PRIMARY, LATER), None, "conflict", {1: PRIMARY, 2: LATER}),
    Case(QUESTION, (TUESDAY, FRIDAY), select(claim(TUESDAY), claim(FRIDAY, "E2"), status="conflict"),
         "conflict", {1: TUESDAY, 2: FRIDAY}),
    Case(QUESTION, (PRIMARY,), None, "excerpt", {1: PRIMARY}, approved=False),
    Case(QUESTION, (PRIMARY,), "timeout", "insufficient", {}),
    Case(QUESTION, (PRIMARY,), "{bad json", "insufficient", {}),
]


def passage(doc_id, content):
    return {
        "document_title": f"Synthetic policy {doc_id}", "category": "GENERAL_POLICY",
        "access_permission": "PUBLIC", "score": 1.0,
        "chunk": {
            "document_id": doc_id, "id": doc_id, "document_version": f"synthetic-version-{doc_id}",
            "index_version": "synthetic-index", "content": content, "section_heading": "Permit",
            "page_number": None, "chunk_index": 0, "locator": {"kind": "line", "position": 1},
        },
    }


def benchmark(repeats: int = 100):
    correct = cited = precise = expected_count = covered = faithful = nonempty = abstained = expected_abstentions = 0
    calls = 0
    latency = []
    real_client = httpx.Client
    with patch.multiple(settings, LLM_PROVIDER="gemini", GEMINI_MODEL="gemini-synthetic",
                        GEMINI_API_KEY="test-only-placeholder", GEMINI_ALLOW_EGRESS=True):
        for case in CASES:
            evidence = [passage(i, content) for i, content in enumerate(case.texts, 1)]
            approvals = [f"1:{i}:synthetic-version-{i}" for i in range(1, len(evidence) + 1)] if case.approved else []

            def transport(request, fixture=case):
                nonlocal calls
                calls += 1
                if fixture.mock == "timeout":
                    raise httpx.ReadTimeout("scripted timeout")
                response_text = fixture.mock if isinstance(fixture.mock, str) else json.dumps(fixture.mock)
                return httpx.Response(200, json={"candidates": [{"finishReason": "STOP", "content": {
                    "parts": [{"text": response_text}],
                }}]})

            with patch.object(settings, "GEMINI_APPROVED_DOCUMENTS", approvals), patch.object(
                httpx, "Client", side_effect=lambda **kwargs: real_client(transport=httpx.MockTransport(transport), **kwargs),
            ):
                for _ in range(repeats):
                    answer = answer_from_evidence(case.question, evidence, 1)
                    if answer.provider_output:
                        latency.append(answer.provider_output.latency_ms)

            sources = {source["document_id"]: source["snippet"] for source in answer.citations}
            correct += answer.outcome == case.outcome and sources == case.expected
            cited += len(sources)
            expected_count += len(case.expected)
            overlap = len(sources.items() & case.expected.items())
            precise += overlap
            covered += overlap
            faithful += sum(text in case.texts[doc_id - 1] and text in answer.content for doc_id, text in sources.items())
            nonempty += len(sources)
            expected_abstentions += case.outcome == "insufficient"
            abstained += case.outcome == "insufficient" and answer.outcome == "insufficient"

    p95 = sorted(latency)[math.ceil(0.95 * len(latency)) - 1]
    print(f"Scripted cases={len(CASES)} answer correctness={correct}/{len(CASES)}")
    print(f"Citation precision={precise}/{cited} coverage={covered}/{expected_count} quote faithfulness={faithful}/{nonempty}")
    print(f"Expected abstentions matched={abstained}/{expected_abstentions}")
    print(f"Mock provider calls={calls} response timings={len(latency)} p50={median(latency):.3f} ms p95={p95:.3f} ms")
    print("Timing covers the in-process mock adapter only. Real provider latency and token usage unavailable.")


if __name__ == "__main__":
    benchmark()
