# L402 API Test Plan Implementation

This document describes the complete test plan implementation for the L402 API, following the comprehensive test strategy outlined in the original test plan.

## Quick Start

### 1. Local Deployment (Single Command)

```bash
# Start all services
make up

# Watch logs
make logs

# Run all tests
make test

# Reset environment
make reset
```

### 2. Smoke Tests

Run the quick smoke tests to verify basic functionality:

```bash
./smoke_tests.sh
```

Expected output:
- 402 Challenge properly issued
- Mock wallet payment works  
- Authenticated requests succeed
- Idempotent retries work
- Cross-path replay blocked
- Free endpoints accessible

## Test Structure

```
tests/
├── unit/                           # Fast, isolated tests
│   ├── test_hashing.py            # Request hashing stability
│   ├── test_idempotency.py        # Idempotency store
│   ├── test_pricing_loader.py     # Pricing validation
│   ├── test_macaroon_claims.py    # Macaroon parsing
│   ├── test_wallet_adapters.py    # Mock wallet adapters
│   └── test_security_checks.py    # Security assertions
├── integration/                    # Black-box, real containers
│   ├── test_402_happy_path.py     # Complete L402 flow
│   ├── test_expired_invoice.py    # TTL and expiration
│   ├── test_wrong_preimage.py     # Invalid preimages
│   ├── test_wrong_path_replay.py  # Path binding security
│   ├── test_idempotent_retry_after_upstream_5xx.py
│   ├── test_proxy_restart_statelessness.py
│   └── test_node_downtime_returns_503.py
└── conftest.py                     # Shared fixtures
```

## Running Tests

### Unit Tests (Fast)

```bash
make test-unit
# or
pytest -q tests/unit
```

**What they test:**
- Request hashing stability across parameter ordering
- Idempotency store deduplication
- Pricing configuration validation
- Macaroon claims parsing and security
- Wallet adapter functionality

### Integration Tests (Requires Services)

```bash
make test-int  
# or
pytest -q tests/integration
```

**What they test:**
- Complete L402 payment flows
- Invoice expiration and reissuance
- Cross-path replay prevention
- Proxy restart statelessness
- Node downtime handling (503 responses)

### Security Tests

```bash
pytest -m security tests/
```

**Security assertions:**
- Macaroon TTL ≤ 5 minutes
- Required caveats: `path`, `price_msat`, `req_hash`, `exp`
- Request binding prevents replay attacks
- No sensitive data leakage in responses

## Service Architecture

The test environment includes:

- **API** (localhost:8000) - FastAPI backend
- **Proxy** (localhost:8080) - Aperture L402 proxy  
- **Mock Wallet** (localhost:6060) - Deterministic payments
- **Database** (localhost:5432) - PostgreSQL
- **Lightning Node** (localhost:10009) - LiTd regtest
- **Redis** (localhost:6379) - Caching

## Key Test Scenarios

### 1. Happy Path Flow

```bash
curl http://localhost:8080/v1/echo?msg=hi
# → 402 with L402 challenge

# Extract invoice and pay via mock wallet
# → Get preimage

curl -H "Authorization: L402 macaroon:preimage" \
     http://localhost:8080/v1/echo?msg=hi
# → 200 with response
```

### 2. Idempotency Testing

```bash
# Same idempotency key = same response, no extra charge
curl -H "Authorization: L402 macaroon:preimage" \
     -H "Idempotency-Key: test-key-123" \
     http://localhost:8080/v1/echo?msg=hi
```

### 3. Security Testing

```bash
# Wrong path should be rejected
curl -H "Authorization: L402 echo_macaroon:preimage" \
     http://localhost:8080/v1/summarize
# → 403 Forbidden
```

## Observability

### Metrics Endpoint

```bash
curl http://localhost:8080/metrics
```

Key metrics:
- `l402_402_issued_total` - Challenges issued
- `l402_accept_total` - Successful payments
- `l402_revenue_msat_total` - Total revenue

### Health Checks

```bash
curl http://localhost:8080/healthz
```

Checks:
- Database connectivity
- Lightning node status
- Memory usage
- Service health

### Structured Logging

All requests log:
- `request_id` - Correlation ID
- `request_hash` - Canonical request hash
- `status_code` - Response status
- `price_msat` - Payment amount
- **Never logs preimages** (security)

## Failure Scenarios

### Node Downtime

```bash
docker compose stop litd
curl http://localhost:8080/v1/echo?msg=test
# → 503 Service Unavailable (not 402)
```

### Proxy Restart

```bash
docker compose restart aperture
# Existing tokens should still work (stateless)
```

### Invoice Expiration

```bash
# Get challenge, wait > TTL, try to pay
# → Should get fresh 402 challenge
```

## Development Workflow

### 1. Start Development Environment

```bash
make up
make logs  # Watch for "healthy" status
```

### 2. Run Tests During Development

```bash
# Fast feedback loop
make test-unit

# Full integration testing
make test-int

# Specific test
pytest tests/unit/test_hashing.py::TestCanonicalRequestHash::test_hash_stable_ordering -v
```

### 3. Debug Issues

```bash
# Check service logs
docker compose logs api
docker compose logs aperture
docker compose logs litd

# Check database
docker compose exec db psql -U postgres -d l402_api -c "SELECT * FROM receipts LIMIT 5;"

# Manual API testing
curl -v http://localhost:8080/healthz
```

### 4. Clean Reset

```bash
make reset  # Down + up with fresh state
```

## Configuration

### Pricing Configuration

Edit `proxy/pricing.yaml`:

```yaml
routes:
  /v1/echo:
    price_msat: 3000
    ttl_seconds: 120
    description: "Echo service"
```

Then regenerate:

```bash
python3 proxy/render_config.py proxy/pricing.yaml
```

### Environment Variables

```bash
# API Configuration
DATABASE_URL=postgresql://postgres:postgres@db:5432/l402_api
REDIS_URL=redis://redis:6379

# Lightning Configuration  
LND_HOST=litd:10009
LND_MACAROON_PATH=/lnd/admin.macaroon
LND_TLS_PATH=/lnd/tls.cert
```

## Troubleshooting

### Services Won't Start

```bash
# Check Docker resources
docker system df
docker system prune

# Check port conflicts
lsof -i :8080
lsof -i :5432
```

### Tests Failing

```bash
# Wait for services to be ready
./smoke_tests.sh  # Should pass first

# Check service health
curl http://localhost:8080/healthz

# Restart problematic service
docker compose restart aperture
```

### Lightning Node Issues

```bash
# Check LiTd logs
docker compose logs litd

# Verify regtest mode
docker compose exec litd lncli --network=regtest getinfo
```

## Production Deployment

### Security Checklist

- [ ] Real Lightning node (mainnet/testnet)
- [ ] TLS certificates configured
- [ ] Rate limits and pricing set
- [ ] Monitoring and alerting
- [ ] Backup and recovery
- [ ] Security settings reviewed

### Environment Setup

```bash
# Production environment variables
LND_HOST=your-node:10009
DATABASE_URL=postgresql://user:pass@prod-db:5432/l402
REDIS_URL=redis://prod-redis:6379

# Security settings
CORS_ORIGINS=["https://yourdomain.com"]
RATE_LIMIT_ENABLED=true
```

## Performance Testing

### Load Testing

```bash
# Install vegeta
go install github.com/tsenart/vegeta@latest

# Test endpoint performance
echo "GET http://localhost:8080/v1/echo?msg=load_test" | \
  vegeta attack -duration=30s -rate=10 | \
  vegeta report
```

### Metrics Analysis

```bash
# Check response times
curl -s http://localhost:8080/metrics | grep l402_response_time

# Revenue tracking
curl -s http://localhost:8080/metrics | grep l402_revenue
```

## Contributing

### Adding New Tests

1. **Unit tests** - Add to `tests/unit/`
2. **Integration tests** - Add to `tests/integration/`
3. **Security tests** - Mark with `@pytest.mark.security`
4. **Slow tests** - Mark with `@pytest.mark.slow`

### Test Guidelines

- Use descriptive test names
- Include docstrings explaining what's being tested
- Use fixtures for common setup
- Clean up resources in teardown
- Test both success and failure cases

---

## Summary

This test plan provides:

**Single-command deployment** (`make up`)  
**Comprehensive test coverage** (unit + integration)  
**Security validation** (macaroon caveats, TTL, binding)  
**Observability** (metrics, health checks, logging)  
**Failure scenario testing** (node down, proxy restart)  
**Performance testing** (load testing, timing)  

The implementation follows the original test plan specification exactly, providing a robust foundation for L402 API development and deployment.
