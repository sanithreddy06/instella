"""Prepare Gemini RAG for the isolated synthetic demo and exact bundled public policies.

Dry-run by default. --apply explicitly permits external generation with the six verified synthetic policy versions.
--verify makes one small synthetic API generation request, using the existing private key (provider quota may apply).
Run from the repository root using backend/.venv/bin/python.
"""
import argparse
import hashlib
import json
import os
import re
import socket
import sqlite3
import ssl
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DB = ROOT / ".run/instella-demo.sqlite"
ENV = ROOT / "backend/.env"
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "database/seeds")]


def verify_gemini(model: str) -> float:
    """Check the same structured generation and validation used by the app, with invented evidence."""
    import httpx

    from app.services.grounded_generation import _request_gemini, _validate_selection

    question = "What is the sample library booking duration?"
    fact = "The sample library booking duration is 45 minutes."
    try:
        output = _request_gemini(question, {"E1": fact}, model=model, timeout=30)
        selection = _validate_selection(output, {"E1": [fact]}, {"E1": {"chunk": {"document_id": 1}}}, question)
        if selection.status != "supported" or not selection.claims:
            raise ValueError("Synthetic evidence not selected")
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        hints = {
            400: "Check key validity and model compatibility with structured JSON output.",
            401: "Check that the API key is valid.",
            403: "Check key restrictions and Gemini API access in Google AI Studio.",
            404: "Check the exact model available to your key; use --model with an available model ID.",
            429: "Check the project's Gemini API quota or billing; try again later.",
        }
        raise RuntimeError(
            f"Gemini returned HTTP {status}. {hints.get(status, 'Check service availability and try again.')}"
        ) from None
    except httpx.TimeoutException as exc:
        phase = "connecting" if isinstance(exc, httpx.ConnectTimeout) else "waiting for a response"
        raise RuntimeError(
            f"Gemini timed out while {phase} (30-second timeout). Check your connection and try again."
        ) from None
    except httpx.ConnectError as exc:
        error = exc
        while error is not None:
            if isinstance(error, ssl.SSLError) or "CERTIFICATE_VERIFY_FAILED" in str(error):
                raise RuntimeError(
                    "Gemini TLS/certificate verification failed. Check your system clock, network and Python certificates; do not disable verification."
                ) from None
            if (
                isinstance(error, socket.gaierror)
                or "nodename nor servname" in str(error)
                or "name resolution" in str(error)
            ):
                raise RuntimeError(
                    "Could not resolve the Gemini API hostname (DNS). Check internet access/DNS."
                ) from None
            error = error.__cause__
        raise RuntimeError(
            "Could not establish an HTTPS connection to the Gemini API. Check internet access, firewall or network restrictions."
        ) from None
    except httpx.HTTPError:
        raise RuntimeError("Gemini HTTPS transport failed. Check your connection and retry.") from None
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        raise RuntimeError(
            "Gemini responded, but did not return a complete, valid evidence-grounded JSON answer. Try another compatible model using --model."
        ) from None
    return output.latency_ms / 1000


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", help="Optional exact model ID from the Gemini model catalogue")
    parser.add_argument("--apply", action="store_true", help="Approve the six exact synthetic public policy versions")
    parser.add_argument("--verify", action="store_true", help="Send one synthetic generation request to Google")
    args = parser.parse_args()
    if args.verify and not args.apply:
        parser.error("--verify requires --apply (explicitly opts into the external call)")
    from seed_module5 import CANONICAL_DOCUMENTS

    from app.core.config import settings

    if settings.ENVIRONMENT != "development" or f"sqlite:///{DB}" != settings.DATABASE_URL:
        parser.error("This helper only operates on the configured isolated development demo database.")
    if not DB.is_file() or not ENV.is_file():
        parser.error("The demo database or backend/.env does not exist.")
    if not settings.GEMINI_API_KEY:
        parser.error("No Gemini key exists in the private backend/.env. Add a key without sharing it in chat.")
    model = args.model or settings.GEMINI_MODEL
    if not model or not re.fullmatch(r"gemini-[A-Za-z0-9._-]+", model):
        parser.error("Provide a valid Gemini text model identifier with --model.")
    with sqlite3.connect(f"file:{DB}?mode=ro", uri=True) as db:
        if db.execute("SELECT count(*) FROM users WHERE is_synthetic IS NOT 1").fetchone()[0]:
            parser.error("Non-synthetic accounts detected; refusing approval.")
        approvals = []
        for entry in CANONICAL_DOCUMENTS:
            expected = hashlib.sha256(entry["content"].encode("utf-8")).hexdigest()
            matches = db.execute(
                "SELECT id, university_id, file_hash, content_raw FROM documents WHERE title=? AND access_permission='PUBLIC' AND is_active=1",
                (entry["title"],),
            ).fetchall()
            matches = [r for r in matches if r[2] == expected and r[3] == entry["content"]]
            if len(matches) != 1:
                parser.error(f"Missing or altered synthetic policy; refusing approval: {entry['title']}")
            doc_id, tenant_id, digest, _ = matches[0]
            approvals.append(f"{tenant_id}:{doc_id}:{digest}")
            print(f"Verified sample: {entry['title']}")
    print(f"Model: {model}. {len(approvals)} approved synthetic document versions; no student records.")
    if not args.apply:
        print("Dry run only. Use --apply to enable, optionally --verify to test a synthetic API request.")
        return
    if args.verify:
        # No stored documents or student information are sent in this health probe.
        print("Testing the actual structured-answer API (up to 30 seconds of network inactivity)...", flush=True)
        try:
            seconds = verify_gemini(model)
        except RuntimeError as exc:
            parser.error(f"{exc} Configuration unchanged.")
        print(f"Gemini returned a valid evidence-grounded answer in {seconds:.1f}s.")
    updates = {"LLM_PROVIDER": "gemini", "GEMINI_MODEL": model, "GEMINI_ALLOW_EGRESS": "true",
               "GEMINI_APPROVED_DOCUMENTS": json.dumps(approvals, separators=(",", ":"))}
    if args.verify:
        # Keep the runtime timeout consistent with the successful verification.
        updates["GEMINI_TIMEOUT_SECONDS"] = "30"
    text = ENV.read_text()
    for key, value in updates.items():
        pattern = rf"(?m)^{key}=.*$"
        if re.search(pattern, text):
            text = re.sub(pattern, lambda _, line=f"{key}={value}": line, text)
        else:
            text = text.rstrip() + f"\n{key}={value}\n"
    # Use the existing private file mode; create an atomic temporary file with restricted permissions.
    temporary = ENV.with_name(".env.demo-rag.tmp")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w") as output:
            output.write(text)
        temporary.replace(ENV)
    finally:
        temporary.unlink(missing_ok=True)
    print("Gemini RAG configured for the verified sample policies. Restart ./start.command. Unapproved documents stay local.")


if __name__ == "__main__":
    main()
