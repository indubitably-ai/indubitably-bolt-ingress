## Indubitably Bolt Ingress (L402)

Build and run pay‑per‑request HTTP APIs over the Lightning Network using the L402 pattern. This repository includes a FastAPI backend, a development L402 proxy (simulating Aperture), and client SDKs for Python and JavaScript that automatically handle payment challenges.

Visit Indubitably: `https://indubitably.ai`

---

### Why Bolt Ingress?

Bolt Ingress adds Lightning‑native monetization directly at your API edge. When a client calls a priced endpoint:

1. The proxy returns HTTP 402 with an L402 challenge (macaroon + Lightning invoice)
2. The client pays the invoice using a supported wallet
3. The client retries the request with payment proof (preimage)
4. The proxy verifies and forwards the authenticated request to your API

```
Client ──▶ Bolt Ingress (L402) ──▶ API ──▶ LN Node
   │            402 + invoice ◀──      └──▶ invoice
   ├── pay invoice ─────────────────────────▶
   └──▶ retry + proof ───────────▶ verify ─▶ forward ─▶ response
```

---

## Quick Start

Prerequisites:

- Docker and Docker Compose
- Bash shell

Start the full development environment (PostgreSQL, Redis, API, and the dev L402 proxy):

```bash
cd infra
./dev-setup.sh
```

Services will be available at:

- API (FastAPI): `http://localhost:8000`
- Bolt Ingress (dev proxy): `http://localhost:8080`
- PostgreSQL: `localhost:5432`
- Redis: `localhost:6379`

Smoke‑test the flow end‑to‑end (uses the dev proxy at port 8080 and the mock wallet):

```bash
./smoke_tests.sh
```

You should see all checks pass, including payment challenge, payment + retry, idempotent retry, and replay protection.

---

## How L402 Works in This Repo

- The development proxy in `proxy/dev_proxy.py` simulates Aperture behavior and serves as the Bolt Ingress at `http://localhost:8080`
- Free routes are forwarded to the API
- Priced routes return a 402 with a `WWW-Authenticate: L402 ...` header that includes a test macaroon and a deterministic mock invoice
- The mock wallet endpoint `GET /mockwallet/pay?invoice=...` returns a deterministic preimage for local testing
- The API binds responses to a canonical request hash and supports idempotency storage

Challenge header shape (example):

```
WWW-Authenticate: L402 macaroon="<base64>", invoice="<string>", price_msat=3000
```

Authenticated retry header:

```
Authorization: L402 <macaroon>:<preimage>
Idempotency-Key: <uuid or string>
```

---

## Endpoints

Free (no charge):

- `GET /healthz` – health check
- `GET /.well-known/pricing.json` – pricing information
- `GET /metrics` – Prometheus‑style metrics (demo format)

Priced (via Bolt Ingress at `http://localhost:8080`):

- `GET /v1/echo?msg=<text>` – 3000 msat
- `POST /v1/summarize` – 5000 msat

Prices and TTLs are defined in `proxy/pricing.yaml` and `infra/aperture/services.yaml` for reference.

---

## Try It With curl

1) Request a priced route to get a 402 challenge

```bash
curl -i "http://localhost:8080/v1/echo?msg=hi"
```

2) Extract the `invoice` and `macaroon` from the `WWW-Authenticate` header, then pay using the mock wallet

```bash
PREIMAGE=$(curl -s "http://localhost:8080/mockwallet/pay?invoice=<invoice>")
```

3) Retry with proof and idempotency key

```bash
curl -i \
  -H "Authorization: L402 <macaroon>:${PREIMAGE}" \
  -H "Idempotency-Key: 00000000-0000-0000-0000-000000000001" \
  "http://localhost:8080/v1/echo?msg=hi"
```

Re‑issuing the same request with the same `Idempotency-Key` will return the cached response without an additional charge.

---

## SDKs

This repo includes SDKs that automatically handle the 402 challenge, payment, and retry flow.

### Python SDK

Location: `sdk-py/`

```python
import asyncio
from l402_client import IndubitablyBoltIngress, MockWallet

async def main():
    wallet = MockWallet(auto_pay=True)
    async with IndubitablyBoltIngress("http://localhost:8080", wallet) as client:
        response = await client.get("/v1/echo?msg=hello")
        print(response.json())

asyncio.run(main())
```

See `sdk-py/README.md` for wallet adapters (LNbits, LND), callbacks, idempotency, and advanced examples.

### JavaScript/TypeScript SDK

Location: `sdk-js/`

```javascript
import { IndubitablyBoltIngress, MockWallet } from '@l402/api-client';

const wallet = new MockWallet(true);
const client = new IndubitablyBoltIngress({ baseUrl: 'http://localhost:8080', wallet });

const { data } = await client.get('/v1/echo?msg=hello');
console.log(data);
```

See `sdk-js/README.md` for WebLN (browser), LNbits, LND adapters, events, and manual control.

---

## Development

### Repository structure

```
indubitably-bolt-ingress/
├── api/                 # FastAPI application
├── proxy/               # Dev L402 proxy (simulates Aperture)
├── infra/               # docker-compose, DB init, setup script
├── sdk-py/              # Python SDK
├── sdk-js/              # JS/TS SDK
├── tests/               # Unit and integration tests
└── smoke_tests.sh       # End-to-end smoke tests
```

### Run locally with Docker

```bash
cd infra
./dev-setup.sh

# View logs
docker-compose logs -f api
docker-compose logs -f dev-proxy

# Stop
docker-compose down
```

The dev proxy runs on `8080` and forwards to the API on `8000`.

### Environment variables (API)

The API reads the following variables (see `api/main.py` and `infra/docker-compose.yml`):

```bash
DATABASE_URL=postgresql://postgres:postgres@localhost:5432/l402_api
REDIS_URL=redis://localhost:6379
```

In Docker, these are set to point at the `db` and `redis` services.

### Database schema

`infra/init.sql` creates:

- `receipts` – payment receipts (invoice hash, preimage, amount, route)
- `idempotency_store` – cached responses keyed by `(idempotency_key, request_hash)`
- `pricing_config` – example pricing table (demo)

---

## Testing

Run the smoke tests (requires the dev environment running):

```bash
./smoke_tests.sh
```

Run the Python tests:

```bash
pytest -q
```

Integration tests target `http://localhost:8080` and exercise:

- 402 challenge issuance
- Payment + authenticated retry
- Idempotent retries
- Cross‑path replay protection

---

## Observability

- `GET /metrics` returns a simple Prometheus exposition (demo)
- Structured request logs are emitted by the API (see `api/observability.py`)

---

## Production Notes

The included dev proxy (`proxy/dev_proxy.py`) is for local development only. For production, deploy a real L402‑capable edge (e.g., Aperture) and point it at your API. Ensure:

- Real Lightning node connectivity and invoice settlement
- TLS termination
- Appropriate CORS and rate limiting
- Durable idempotency and receipt storage

---

## Support and Links

- Website: `https://indubitably.ai`
- Docs and updates: `https://indubitably.ai`

---

## License and Attribution

See `LICENSE` for license details.

Copyright © 2025 Indubitably, Inc.

# L402 API - Pay-per-Request API over Lightning Network

A complete implementation of L402 (Lightning HTTP 402) protocol for building pay-per-request APIs. This project demonstrates how to create APIs that require Lightning Network payments for access, with automatic payment handling in client SDKs.

## Quick Start

```bash
# Clone the repository
git clone https://github.com/your-org/l402-api.git
cd l402-api

# Start the development environment
cd infra
./dev-setup.sh

# Test the API
curl http://localhost:8000/healthz                    # Free endpoint
curl http://localhost:8082/v1/echo?msg=hello         # Returns 402 Payment Required
```

## What is L402?

L402 is a protocol that extends HTTP 402 (Payment Required) to work with Lightning Network payments. When a client makes a request to a protected endpoint:

1. **402 Response**: Server returns `402 Payment Required` with a Lightning invoice
2. **Payment**: Client pays the Lightning invoice 
3. **Retry**: Client retries the request with payment proof
4. **Success**: Server validates payment and returns the requested data

## Architecture

```
┌─────────────┐    ┌─────────────┐    ┌─────────────┐    ┌─────────────┐
│   Client    │    │  Aperture   │    │  FastAPI    │    │ Lightning   │
│    SDK      │    │   Proxy     │    │     API     │    │    Node     │
└─────────────┘    └─────────────┘    └─────────────┘    └─────────────┘
       │                   │                   │                   │
       │ 1. GET /v1/echo   │                   │                   │
       │──────────────────▶│                   │                   │
       │                   │ 2. Check payment  │                   │
       │                   │──────────────────▶│                   │
       │                   │                   │ 3. Create invoice │
       │                   │                   │──────────────────▶│
       │ 4. 402 + Invoice  │                   │                   │
       │◀──────────────────│                   │                   │
       │ 5. Pay invoice    │                   │                   │
       │─────────────────────────────────────────────────────────▶│
       │ 6. GET + Auth     │                   │                   │
       │──────────────────▶│ 7. Verify & fwd   │                   │
       │                   │──────────────────▶│                   │
       │ 8. Response       │                   │                   │
       │◀──────────────────│◀──────────────────│                   │
```

## Project Structure

```
l402-api/
├── infra/              # Infrastructure & deployment
│   ├── docker-compose.yml
│   ├── dev-setup.sh
│   └── aperture/       # Aperture proxy config
├── api/                # FastAPI backend
│   ├── main.py
│   ├── receipts_worker.py
│   └── requirements.txt
├── sdk-py/             # Python client SDK
│   ├── src/l402_client/
│   └── examples/
├── sdk-js/             # JavaScript/TypeScript SDK
│   ├── src/
│   └── examples/
├── proxy/              # Proxy configuration
└── ops/                # Monitoring & operations
```

## Components

### Aperture Proxy
- **Purpose**: L402 reverse proxy that handles payment challenges and verification
- **Features**: Invoice generation, macaroon validation, request forwarding
- **Config**: YAML-based pricing and routing rules

### FastAPI Backend  
- **Purpose**: Business logic API with idempotency and request hashing
- **Endpoints**: `/v1/echo`, `/v1/summarize`, `/healthz`, `/.well-known/pricing.json`
- **Features**: Request canonicalization, idempotency store, receipt tracking

### Lightning Node (LiTd)
- **Purpose**: Generates invoices and settles payments
- **Mode**: Regtest for development, mainnet/testnet for production
- **Integration**: gRPC/REST API for invoice operations

### Client SDKs
- **Python**: `l402-api-client` with asyncio support
- **JavaScript**: `@l402/api-client` for browser and Node.js
- **Features**: Automatic payment handling, multiple wallet adapters, event callbacks

## Development Setup

### Prerequisites
- Docker & Docker Compose
- Python 3.11+ (for API development)
- Node.js 18+ (for JS SDK development)
- `mkcert` (optional, for trusted local certificates)

### Start Development Environment

```bash
cd infra
./dev-setup.sh
```

This will start:
- **API**: http://localhost:8000
- **Proxy**: http://localhost:8082  
- **Database**: localhost:5432
- **Lightning Node**: localhost:10009 (gRPC), localhost:8080 (REST)
- **LiTd UI**: https://localhost:8443

### Test the Setup

```bash
# Test free endpoint
curl http://localhost:8000/healthz

# Test pricing info
curl http://localhost:8000/.well-known/pricing.json

# Test paid endpoint (should return 402)
curl -v http://localhost:8082/v1/echo?msg=hello

# Check logs
docker-compose logs -f api
docker-compose logs -f aperture
```

## Using the SDKs

### Python SDK

```python
import asyncio
from l402_client import IndubitablyBoltIngress, MockWallet

async def main():
    wallet = MockWallet(auto_pay=True)
    
    async with IndubitablyBoltIngress("http://localhost:8082", wallet) as client:
        response = await client.get("/v1/echo?msg=hello")
        print(response.json())

asyncio.run(main())
```

### JavaScript SDK

```javascript
import { IndubitablyBoltIngress, MockWallet } from '@l402/api-client';

const wallet = new MockWallet(true);
const client = new IndubitablyBoltIngress({
  baseUrl: 'http://localhost:8082',
  wallet,
});

const response = await client.get('/v1/echo?msg=hello');
console.log(response.data);
```

## Wallet Adapters

### Supported Wallets

| Wallet | Python SDK | JS SDK | Environment |
|--------|------------|--------|-------------|
| Mock (Testing) | yes | yes | Development |
| LNbits | yes | yes | All |
| WebLN | no | yes | Browser |
| LND REST | yes | yes | Server |
| NWC | no | WIP | All |

### Configuration Examples

**LNbits Wallet:**
```python
from l402_client import LNbitsWallet

wallet = LNbitsWallet(
    base_url="https://legend.lnbits.com",
    api_key="your_lnbits_invoice_key"
)
```

**WebLN (Browser):**
```javascript
import { WebLNWallet } from '@l402/api-client';

const wallet = new WebLNWallet(); // Works with Alby, etc.
```

## API Endpoints

### Free Endpoints
- `GET /healthz` - Health check
- `GET /.well-known/pricing.json` - Pricing information

### Paid Endpoints  
- `GET /v1/echo?msg=<text>` - Echo service (3000 msat)
- `POST /v1/summarize` - Text summarization (5000 msat)

### Admin Endpoints (Development)
- `POST /admin/refund` - Create refunds

## Security Features

- **Request Binding**: Macaroons bound to specific request hashes
- **Time Limits**: TTL-based token expiration (default: 2 minutes)
- **Idempotency**: Duplicate request protection
- **Rate Limiting**: Per-route and per-IP limits
- **TLS**: HTTPS everywhere in production

## Monitoring & Operations

### Metrics (Planned)
- Payment success/failure rates
- Revenue per endpoint
- Response times
- Invoice settlement times

### Logging
- Structured JSON logs
- Request correlation IDs
- Payment event tracking
- Error aggregation

## Testing

### Unit Tests
```bash
# Python SDK
cd sdk-py
pytest

# JavaScript SDK  
cd sdk-js
npm test

# API
cd api
pytest
```

### Integration Tests
```bash
# End-to-end with real Lightning payments
cd infra
docker-compose up -d
python ../tests/integration_test.py
```

### Load Testing
```bash
# Test with mock payments
cd tests
python load_test.py --rps 100 --duration 60
```

## Deployment

### Production Checklist
- [ ] Configure real Lightning node (mainnet/testnet)
- [ ] Set up proper TLS certificates
- [ ] Configure rate limits and pricing
- [ ] Set up monitoring and alerting
- [ ] Configure backup and recovery
- [ ] Review security settings

### Environment Variables
```bash
# API
DATABASE_URL=postgresql://user:pass@host:5432/db
REDIS_URL=redis://host:6379

# Lightning
LND_HOST=your-node:10009
LND_MACAROON_PATH=/path/to/admin.macaroon
LND_TLS_PATH=/path/to/tls.cert

# Aperture
APERTURE_ETCD_HOST=etcd:2379
```

## Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Add tests
5. Submit a pull request

### Development Guidelines
- Follow existing code style
- Add tests for new features
- Update documentation
- Test with real Lightning payments

## Resources

- [L402 Protocol Specification](https://github.com/lightninglabs/L402)
- [Aperture Documentation](https://github.com/lightninglabs/aperture)
- [Lightning Network](https://lightning.network/)
- [FastAPI Documentation](https://fastapi.tiangolo.com/)

## License

MIT License - see [LICENSE](LICENSE) file for details.

## Support

- **Issues**: [GitHub Issues](https://github.com/your-org/l402-api/issues)
- **Discussions**: [GitHub Discussions](https://github.com/your-org/l402-api/discussions)
- **Documentation**: [Wiki](https://github.com/your-org/l402-api/wiki)

---

**Built with Lightning Network**
