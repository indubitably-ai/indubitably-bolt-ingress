"""
Development L402 proxy that simulates Aperture behavior for integration tests.

Behavior:
- For priced routes, unauthenticated requests return 402 with L402 challenge
  containing a test macaroon and a mock invoice. The mock invoice preimage is
  defined as sha256(invoice), which is also returned by /mockwallet/pay.
- For authenticated requests (Authorization: L402 macaroon:preimage), the proxy
  validates that the macaroon matches the request path and hash, and that the
  preimage equals sha256(invoice). If valid, it forwards the request to the API.
- Free routes (/healthz and /.well-known/pricing.json) are forwarded directly.

This service is intended for local testing only.
"""
import hashlib
import os
from typing import Dict, Tuple

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse, PlainTextResponse
from api.macaroon_claims import MacaroonParser, L402Validator


API_BASE = os.getenv("API_BASE", "http://api:8000")

PRICED_ROUTES: Dict[str, Tuple[str, int, int]] = {
    "/v1/echo": ("GET", 3000, 120),
    "/v1/summarize": ("POST", 5000, 120),
}

FREE_ROUTES = {
    ("GET", "/healthz"),
    ("GET", "/.well-known/pricing.json"),
}

# In-memory store: request_hash -> invoice
REQUEST_INVOICES: Dict[str, str] = {}


def canonical_request_hash(method: str, path: str, query: str, body: bytes) -> str:
    if query:
        # Sort query string parameters
        params = [p.split("=", 1) if "=" in p else [p, ""] for p in query.split("&")]
        params.sort(key=lambda x: x[0])
        canonical_query = "&".join(f"{k}={v}" for k, v in params)
    else:
        canonical_query = ""
    body_hash = hashlib.sha256(body or b"").hexdigest()
    canonical = f"{method.upper()}|{path}|{canonical_query}|{body_hash}"
    return hashlib.sha256(canonical.encode()).hexdigest()


def make_mock_invoice(path: str, req_hash: str, price_msat: int) -> str:
    # Deterministic mock invoice string for the request
    seed = f"inv|{path}|{req_hash}|{price_msat}".encode()
    return hashlib.sha256(seed).hexdigest()


def make_www_authenticate(macaroon: str, invoice: str, price_msat: int) -> str:
    return f'L402 macaroon="{macaroon}", invoice="{invoice}", price_msat={price_msat}'


app = FastAPI(title="Dev L402 Proxy", version="0.1.0")


@app.get("/mockwallet/pay")
async def mockwallet_pay(invoice: str):
    # Return preimage as sha256(invoice)
    preimage = hashlib.sha256(invoice.encode()).hexdigest()[:64]
    return PlainTextResponse(preimage)


@app.api_route("/{full_path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
async def proxy_all(full_path: str, request: Request):
    method = request.method
    path = "/" + full_path
    query = request.url.query
    body = await request.body()

    # Compute request hash
    req_hash = canonical_request_hash(method, path, query, body)

    # Free routes: forward directly
    if (method, path) in FREE_ROUTES:
        async with httpx.AsyncClient(base_url=API_BASE, timeout=30.0) as client:
            upstream = await client.request(method, path, params=request.query_params, content=body, headers={k: v for k, v in request.headers.items() if k.lower() != "host"})
        response = Response(content=upstream.content, status_code=upstream.status_code, headers=dict(upstream.headers))
        response.headers["X-Request-Hash"] = req_hash
        return response

    # Determine if priced route
    priced = None
    for route, (allowed_method, price_msat, ttl) in PRICED_ROUTES.items():
        if path.startswith(route):
            # If method mismatches (e.g., GET on a POST route), still issue 402 challenge
            method_ok = method.upper() == allowed_method
            priced = (route, price_msat, ttl, method_ok)
            break

    if not priced:
        # Default: forward
        async with httpx.AsyncClient(base_url=API_BASE, timeout=30.0) as client:
            upstream = await client.request(method, path, params=request.query_params, content=body, headers={k: v for k, v in request.headers.items() if k.lower() != "host"})
        response = Response(content=upstream.content, status_code=upstream.status_code, headers=dict(upstream.headers))
        response.headers["X-Request-Hash"] = req_hash
        return response

    route, price_msat, ttl, method_ok = priced

    # Check Authorization
    auth = request.headers.get("Authorization")
    if (not auth or not auth.startswith("L402 ")) or not method_ok:
        # Issue challenge
        invoice = REQUEST_INVOICES.get(req_hash)
        if not invoice:
            invoice = make_mock_invoice(path, req_hash, price_msat)
            REQUEST_INVOICES[req_hash] = invoice
        macaroon = MacaroonParser.create_test_macaroon(path=path, price_msat=price_msat, req_hash=req_hash, ttl_seconds=ttl, invoice_hash=hashlib.sha256(invoice.encode()).hexdigest())
        headers = {
            "WWW-Authenticate": make_www_authenticate(macaroon, invoice, price_msat),
            "X-Request-Hash": req_hash,
        }
        return Response(status_code=402, headers=headers)

    # Validate Authorization
    try:
        macaroon, preimage = L402Validator.parse_l402_header(auth)
        claims = MacaroonParser.parse_macaroon(macaroon)
        if not claims.matches_request(path, req_hash):
            return JSONResponse({"error": "macaroon mismatch"}, status_code=403)
        # Check preimage equals sha256(invoice)
        invoice = REQUEST_INVOICES.get(req_hash)
        if not invoice:
            # If no invoice known for this request hash, generate deterministically
            invoice = make_mock_invoice(path, req_hash, price_msat)
            REQUEST_INVOICES[req_hash] = invoice
        expected_preimage = hashlib.sha256(invoice.encode()).hexdigest()
        # Reject leading/trailing whitespace explicitly
        if preimage != preimage.strip():
            return JSONResponse({"error": "invalid preimage format"}, status_code=400)
        if preimage != expected_preimage:
            return JSONResponse({"error": "invalid preimage"}, status_code=401)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=400)

    # Forward to API
    async with httpx.AsyncClient(base_url=API_BASE, timeout=30.0) as client:
        upstream = await client.request(
            method,
            path,
            params=request.query_params,
            content=body,
            headers={k: v for k, v in request.headers.items() if k.lower() not in {"host", "authorization"}},
        )

    response = Response(content=upstream.content, status_code=upstream.status_code, headers=dict(upstream.headers))
    response.headers["X-Request-Hash"] = req_hash
    return response


