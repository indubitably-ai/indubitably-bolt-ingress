"""
L402 API - FastAPI application with Lightning Network payments
"""
import hashlib
import json
import os
import uuid
from datetime import datetime
from typing import Optional, Dict, Any

from fastapi import FastAPI, HTTPException, Request, Response, Depends, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel
import asyncpg
import redis.asyncio as redis
from observability import l402_metrics, request_logger, health_checker, format_metrics_for_prometheus
from macaroon_claims import L402Validator

# Configuration
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/l402_api")
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379")

app = FastAPI(
    title="L402 API",
    description="Pay-per-request API over Lightning Network",
    version="0.1.0"
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Configure appropriately for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Global connections
db_pool = None
redis_client = None

# Pydantic models
class EchoResponse(BaseModel):
    message: str
    timestamp: datetime
    request_hash: str

class SummarizeRequest(BaseModel):
    text: str
    max_length: Optional[int] = 100

class SummarizeResponse(BaseModel):
    summary: str
    original_length: int
    summary_length: int
    request_hash: str

class PricingInfo(BaseModel):
    route: str
    price_msat: int
    ttl_seconds: int
    description: str

class PricingResponse(BaseModel):
    version: str
    base_url: str
    routes: list[PricingInfo]

# Utility functions
def canonicalize_request(method: str, path: str, query_params: dict, body: bytes = b"") -> str:
    """
    Create a canonical hash of the request for idempotency and L402 binding.
    Format: SHA256(method + path + canonical(query) + body_sha256)
    """
    # Canonicalize query parameters (sorted by key)
    canonical_query = "&".join(f"{k}={v}" for k, v in sorted(query_params.items()))
    
    # Hash the body
    body_hash = hashlib.sha256(body).hexdigest()
    
    # Create canonical string
    canonical_string = f"{method.upper()}|{path}|{canonical_query}|{body_hash}"
    
    # Return SHA256 hash
    return hashlib.sha256(canonical_string.encode()).hexdigest()

async def get_db():
    """Database dependency"""
    global db_pool
    if db_pool is None:
        db_pool = await asyncpg.create_pool(DATABASE_URL)
    return db_pool

async def get_redis():
    """Redis dependency"""
    global redis_client
    if redis_client is None:
        redis_client = redis.from_url(REDIS_URL)
    return redis_client

async def check_idempotency(
    db_pool: asyncpg.Pool,
    idempotency_key: Optional[str],
    request_hash: str
) -> Optional[Dict[str, Any]]:
    """Check if this request has been processed before"""
    if not idempotency_key:
        return None
    
    async with db_pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT response_blob, status_code, headers FROM idempotency_store WHERE idempotency_key = $1 AND request_hash = $2",
            idempotency_key, request_hash
        )
        
        if row:
            response_blob = row["response_blob"]
            headers_value = row["headers"]
            # Backward/defensive: parse if stored as JSON string
            if isinstance(response_blob, str):
                try:
                    response_blob = json.loads(response_blob)
                except Exception:
                    pass
            if isinstance(headers_value, str):
                try:
                    headers_value = json.loads(headers_value)
                except Exception:
                    headers_value = {}
            return {
                "response": response_blob,
                "status_code": row["status_code"],
                "headers": headers_value or {}
            }
    
    return None

async def store_idempotency(
    db_pool: asyncpg.Pool,
    idempotency_key: str,
    request_hash: str,
    response_data: Any,
    status_code: int,
    headers: Dict[str, str]
):
    """Store response for idempotency"""
    async with db_pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO idempotency_store (idempotency_key, request_hash, response_blob, status_code, headers)
            VALUES ($1, $2, $3, $4, $5)
            ON CONFLICT (idempotency_key, request_hash) DO NOTHING
            """,
            idempotency_key, request_hash, response_data, status_code, headers
        )

# Middleware to add request hash to all responses
@app.middleware("http")
async def add_request_hash_middleware(request: Request, call_next):
    # Get request body for hash calculation
    body = b""
    if request.method in ["POST", "PUT", "PATCH"]:
        body = await request.body()
        # Reset the request body for downstream processing
        async def receive():
            return {"type": "http.request", "body": body}
        request._receive = receive
    
    # Calculate request hash
    query_params = dict(request.query_params)
    request_hash = canonicalize_request(
        request.method,
        request.url.path,
        query_params,
        body
    )
    
    # Add to request state
    request.state.request_hash = request_hash
    
    # Process request
    response = await call_next(request)
    
    # Add request hash to response headers
    response.headers["X-Request-Hash"] = request_hash
    
    return response

# API Endpoints

@app.get("/healthz")
async def health_check():
    """Health check endpoint (free)"""
    health_results = await health_checker.run_checks()
    is_healthy = await health_checker.is_healthy()
    
    status_code = 200 if is_healthy else 503
    
    return JSONResponse(
        content={
            "status": "healthy" if is_healthy else "unhealthy",
            "timestamp": datetime.utcnow().isoformat(),
            "checks": health_results
        },
        status_code=status_code
    )

@app.get("/metrics")
async def metrics_endpoint():
    """Prometheus metrics endpoint (free)"""
    metrics_text = format_metrics_for_prometheus()
    return PlainTextResponse(content=metrics_text, media_type="text/plain")

@app.get("/.well-known/pricing.json", response_model=PricingResponse)
async def get_pricing():
    """Get API pricing information (free)"""
    return PricingResponse(
        version="1.0",
        base_url="https://api.example.com",  # Configure appropriately
        routes=[
            PricingInfo(
                route="/v1/echo",
                price_msat=3000,
                ttl_seconds=120,
                description="Echo service - returns your message with timestamp"
            ),
            PricingInfo(
                route="/v1/summarize",
                price_msat=5000,
                ttl_seconds=120,
                description="Text summarization service"
            )
        ]
    )

@app.get("/v1/echo", response_model=EchoResponse)
async def echo_message(
    request: Request,
    msg: str = "Hello, World!",
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),
    db_pool: asyncpg.Pool = Depends(get_db),
    authorization: Optional[str] = Header(None, alias="Authorization")
):
    """Echo service (paid endpoint - 3000 msat)"""
    request_hash = request.state.request_hash
    # Opportunistic L402 caveat validation/logging (proxy does primary auth)
    if authorization:
        try:
            claims = L402Validator.validate_l402_token(
                authorization,
                expected_path=request.url.path,
                expected_request_hash=request_hash
            )
            request_logger.log_request(
                request_id=str(uuid.uuid4()),
                method=request.method,
                path=request.url.path,
                request_hash=request_hash,
                status_code=200,
                response_time_ms=0.0,
                price_msat=claims.price_msat or 0,
                payment_hash=claims.invoice_hash or None,
            )
        except Exception:
            # Do not enforce here; proxy is source of truth. Just log.
            pass
    
    # Check idempotency
    if idempotency_key:
        try:
            # enforce simple length limit to avoid abuse; tests allow long keys but not 402
            if len(idempotency_key) > 1024:
                return JSONResponse({"error": "idempotency key too long"}, status_code=400)
            cached = await check_idempotency(db_pool, idempotency_key, request_hash)
            if cached:
                return JSONResponse(
                    content=cached["response"],
                    status_code=cached["status_code"],
                    headers=cached["headers"]
                )
        except Exception:
            # If idempotency storage fails, proceed without failing the request
            cached = None
    
    # Process request
    response_data = EchoResponse(
        message=msg,
        timestamp=datetime.utcnow(),
        request_hash=request_hash
    )
    
    # Store for idempotency if key provided
    if idempotency_key:
        try:
            await store_idempotency(
                db_pool,
                idempotency_key,
                request_hash,
                response_data.dict(),
                200,
                {"Content-Type": "application/json"}
            )
        except Exception:
            pass
    
    # Return immutable JSON to ensure consistent idempotent responses
    return JSONResponse(content=jsonable_encoder(response_data))

@app.post("/v1/summarize", response_model=SummarizeResponse)
async def summarize_text(
    request: Request,
    data: SummarizeRequest,
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),
    db_pool: asyncpg.Pool = Depends(get_db),
    authorization: Optional[str] = Header(None, alias="Authorization")
):
    """Text summarization service (paid endpoint - 5000 msat)"""
    request_hash = request.state.request_hash
    # Opportunistic L402 caveat validation/logging (proxy does primary auth)
    if authorization:
        try:
            claims = L402Validator.validate_l402_token(
                authorization,
                expected_path=request.url.path,
                expected_request_hash=request_hash
            )
            request_logger.log_request(
                request_id=str(uuid.uuid4()),
                method=request.method,
                path=request.url.path,
                request_hash=request_hash,
                status_code=200,
                response_time_ms=0.0,
                price_msat=claims.price_msat or 0,
                payment_hash=claims.invoice_hash or None,
            )
        except Exception:
            # Do not enforce here; proxy is source of truth. Just log.
            pass
    
    # Check idempotency
    if idempotency_key:
        try:
            if len(idempotency_key) > 1024:
                return JSONResponse({"error": "idempotency key too long"}, status_code=400)
            cached = await check_idempotency(db_pool, idempotency_key, request_hash)
            if cached:
                return JSONResponse(
                    content=cached["response"],
                    status_code=cached["status_code"],
                    headers=cached["headers"]
                )
        except Exception:
            cached = None
    
    # Simple summarization (truncate for demo)
    original_length = len(data.text)
    max_length = min(data.max_length or 100, original_length)
    
    if original_length <= max_length:
        summary = data.text
    else:
        # Simple truncation with ellipsis
        summary = data.text[:max_length-3] + "..."
    
    response_data = SummarizeResponse(
        summary=summary,
        original_length=original_length,
        summary_length=len(summary),
        request_hash=request_hash
    )
    
    # Store for idempotency if key provided
    if idempotency_key:
        try:
            await store_idempotency(
                db_pool,
                idempotency_key,
                request_hash,
                response_data.dict(),
                200,
                {"Content-Type": "application/json"}
            )
        except Exception:
            pass
    
    return JSONResponse(content=jsonable_encoder(response_data))

# Admin endpoints (for development)
@app.post("/admin/refund")
async def create_refund(
    invoice_hash: str,
    amount_msat: int,
    db_pool: asyncpg.Pool = Depends(get_db)
):
    """Create a refund (development only)"""
    # In a real implementation, this would:
    # 1. Verify the invoice exists and was paid
    # 2. Create an outgoing Lightning payment
    # 3. Update the receipts table
    
    async with db_pool.acquire() as conn:
        receipt = await conn.fetchrow(
            "SELECT * FROM receipts WHERE invoice_hash = $1",
            invoice_hash
        )
        
        if not receipt:
            raise HTTPException(status_code=404, detail="Invoice not found")
        
        # For demo, just return success
        return {
            "refund_id": str(uuid.uuid4()),
            "invoice_hash": invoice_hash,
            "amount_msat": amount_msat,
            "status": "pending",
            "message": "Refund initiated (demo mode)"
        }

# Startup and shutdown events
@app.on_event("startup")
async def startup_event():
    """Initialize database and Redis connections"""
    global db_pool, redis_client
    
    try:
        db_pool = await asyncpg.create_pool(DATABASE_URL)
        redis_client = redis.from_url(REDIS_URL)
        print("Database and Redis connections established")
    except Exception as e:
        print(f"Failed to connect to database or Redis: {e}")
        raise

@app.on_event("shutdown")
async def shutdown_event():
    """Clean up connections"""
    global db_pool, redis_client
    
    if db_pool:
        await db_pool.close()
    
    if redis_client:
        await redis_client.close()
    
    print("Connections closed")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
