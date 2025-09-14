# L402 API Client (Python)

Python client library for L402 (Lightning HTTP 402) APIs. Automatically handles Lightning Network payments for HTTP requests.

## Installation

```bash
pip install l402-api-client
```

### Optional Dependencies

```bash
# For LND wallet support
pip install l402-api-client[lnd]

# For development
pip install l402-api-client[dev]
```

## Quick Start

```python
import asyncio
from l402_client import IndubitablyBoltIngress, MockWallet

async def main():
    # Create a wallet (MockWallet for testing)
    wallet = MockWallet(auto_pay=True)
    
    # Create client
    async with IndubitablyBoltIngress("http://localhost:8082", wallet) as client:
        # This will automatically pay if required
        response = await client.get("/v1/echo?msg=hello")
        print(response.json())

asyncio.run(main())
```

## Wallet Adapters

### Mock Wallet (Testing)

```python
from l402_client import MockWallet

# Auto-pay all invoices
wallet = MockWallet(auto_pay=True)

# Simulate payment failures
wallet = MockWallet(auto_pay=True, fail_rate=0.1)  # 10% failure rate
```

### LNbits Wallet

```python
from l402_client import LNbitsWallet

wallet = LNbitsWallet(
    base_url="https://legend.lnbits.com",
    api_key="your_lnbits_invoice_key"
)
```

### LND Wallet

```python
from l402_client import LNDWallet

wallet = LNDWallet(
    host="localhost:10009",
    macaroon_path="/path/to/admin.macaroon",
    tls_cert_path="/path/to/tls.cert"
)
```

## Advanced Usage

### Event Callbacks

```python
def on_invoice_received(invoice: str, amount_msat: int):
    print(f"Invoice: {invoice[:20]}... ({amount_msat} msat)")

def on_payment_success(payment_result):
    print(f"Payment successful: {payment_result.preimage}")

async with IndubitablyBoltIngress(
    "http://localhost:8082",
    wallet,
    max_fee_msat=10000,  # Maximum 10 sats fee
    on_invoice=on_invoice_received,
    on_payment_success=on_payment_success
) as client:
    response = await client.post("/v1/summarize", json={
        "text": "Long text to summarize...",
        "max_length": 50
    })
```

### Manual Payment Control

```python
# Disable auto-pay to handle payments manually
async with IndubitablyBoltIngress("http://localhost:8082", wallet, auto_pay=False) as client:
    try:
        response = await client.get("/v1/echo")
    except PaymentError as e:
        print(f"Payment required: {e}")
        # Handle payment manually
```

### Idempotency

```python
# Requests with the same idempotency key won't be charged twice
headers = {"Idempotency-Key": "my-unique-key-123"}

response1 = await client.get("/v1/echo", headers=headers)
response2 = await client.get("/v1/echo", headers=headers)  # Same response, no charge
```

## API Reference

### IndubitablyBoltIngress

```python
IndubitablyBoltIngress(
    base_url: str,
    wallet: WalletAdapter,
    max_fee_msat: Optional[int] = None,
    timeout_ms: Optional[int] = 30000,
    auto_pay: bool = True,
    on_invoice: Optional[Callable] = None,
    on_payment_start: Optional[Callable] = None,
    on_payment_success: Optional[Callable] = None,
    on_payment_failure: Optional[Callable] = None,
    on_retry: Optional[Callable] = None,
)
```

**Methods:**
- `get(url, **kwargs)` - GET request
- `post(url, **kwargs)` - POST request  
- `put(url, **kwargs)` - PUT request
- `delete(url, **kwargs)` - DELETE request
- `patch(url, **kwargs)` - PATCH request

### Wallet Adapters

All wallet adapters implement the `WalletAdapter` interface:

```python
class WalletAdapter(ABC):
    async def pay_invoice(self, invoice: str, max_fee_msat: Optional[int] = None, 
                         timeout_ms: Optional[int] = None) -> PaymentResult:
        """Pay a Lightning invoice"""
        pass
    
    async def get_info(self) -> Dict[str, Any]:
        """Get wallet information"""
        pass
```

## Error Handling

```python
from l402_client import L402Error, PaymentError, WalletError

try:
    response = await client.get("/v1/echo")
except PaymentError as e:
    print(f"Payment failed: {e}")
except WalletError as e:
    print(f"Wallet error: {e}")
except L402Error as e:
    print(f"L402 error: {e}")
```

## Development

```bash
# Clone the repository
git clone https://github.com/your-org/l402-api.git
cd l402-api/sdk-py

# Install in development mode
pip install -e .[dev]

# Run tests
pytest

# Format code
black src/
isort src/
```

## License

MIT License - see LICENSE file for details.
