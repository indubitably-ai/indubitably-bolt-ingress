# L402 API Client (JavaScript/TypeScript)

JavaScript/TypeScript client library for L402 (Lightning HTTP 402) APIs. Automatically handles Lightning Network payments for HTTP requests.

## Installation

```bash
npm install @l402/api-client
```

## Quick Start

### Browser (with WebLN)

```javascript
import { IndubitablyBoltIngress, WebLNWallet } from '@l402/api-client';

async function main() {
  // Create WebLN wallet (works with Alby, etc.)
  const wallet = new WebLNWallet();
  
  // Create client
  const client = new IndubitablyBoltIngress({
    baseUrl: 'http://localhost:8082',
    wallet,
    maxFeeMsat: 10000, // 10 sats max
  });
  
  // This will automatically pay if required
  const response = await client.get('/v1/echo?msg=hello');
  console.log(response.data);
}

main().catch(console.error);
```

### Node.js (with LNbits)

```javascript
import { IndubitablyBoltIngress, LNbitsWallet } from '@l402/api-client';

async function main() {
  // Create LNbits wallet
  const wallet = new LNbitsWallet(
    'https://legend.lnbits.com',
    'your_lnbits_invoice_key'
  );
  
  // Create client
  const client = new IndubitablyBoltIngress({
    baseUrl: 'http://localhost:8082',
    wallet,
  });
  
  const response = await client.post('/v1/summarize', {
    data: {
      text: 'Long text to summarize...',
      maxLength: 50
    }
  });
  
  console.log(response.data);
}

main().catch(console.error);
```

### Testing (with Mock Wallet)

```javascript
import { IndubitablyBoltIngress, MockWallet } from '@l402/api-client';

const wallet = new MockWallet(true); // auto-pay enabled
const client = new IndubitablyBoltIngress({
  baseUrl: 'http://localhost:8082',
  wallet,
});

const response = await client.get('/v1/echo?msg=test');
console.log(response.data);
```

## Wallet Adapters

### WebLN Wallet (Browser)

Works with browser extension wallets like Alby:

```javascript
import { WebLNWallet } from '@l402/api-client';

const wallet = new WebLNWallet();
```

### LNbits Wallet

```javascript
import { LNbitsWallet } from '@l402/api-client';

const wallet = new LNbitsWallet(
  'https://legend.lnbits.com',
  'your_lnbits_invoice_key'
);
```

### LND Wallet

```javascript
import { LNDWallet } from '@l402/api-client';

const wallet = new LNDWallet(
  'https://your-lnd-node.com:8080',
  'your_admin_macaroon_hex'
);
```

### Mock Wallet (Testing)

```javascript
import { MockWallet } from '@l402/api-client';

// Auto-pay all invoices
const wallet = new MockWallet(true);

// Simulate payment failures
const wallet = new MockWallet(true, 0.1); // 10% failure rate
```

## Advanced Usage

### Event Callbacks

```javascript
const client = new IndubitablyBoltIngress({
  baseUrl: 'http://localhost:8082',
  wallet,
  onInvoice: (invoice, amountMsat) => {
    console.log(`Invoice: ${invoice.slice(0, 20)}... (${amountMsat} msat)`);
  },
  onPaymentStart: (invoice) => {
    console.log(`Starting payment...`);
  },
  onPaymentSuccess: (result) => {
    console.log(`Payment successful: ${result.preimage}`);
  },
  onPaymentFailure: (error) => {
    console.error(`Payment failed: ${error.message}`);
  },
  onRetry: (url) => {
    console.log(`Retrying request to: ${url}`);
  },
});
```

### Manual Payment Control

```javascript
const client = new IndubitablyBoltIngress({
  baseUrl: 'http://localhost:8082',
  wallet,
  autoPay: false, // Disable automatic payments
});

try {
  const response = await client.get('/v1/echo');
} catch (error) {
  if (error.name === 'PaymentError') {
    console.log('Payment required - handle manually');
  }
}
```

### Request Configuration

```javascript
// Custom headers and parameters
const response = await client.get('/v1/echo', {
  headers: {
    'Idempotency-Key': 'my-unique-key-123',
    'Custom-Header': 'value',
  },
  params: {
    msg: 'hello world',
    format: 'json',
  },
  timeout: 10000, // 10 second timeout
});

// POST with data
const response = await client.post('/v1/summarize', {
  data: {
    text: 'Text to summarize...',
    maxLength: 100,
  },
  headers: {
    'Content-Type': 'application/json',
  },
});
```

## API Reference

### IndubitablyBoltIngress

```typescript
interface IndubitablyBoltIngressConfig {
  baseUrl: string;
  wallet: WalletAdapter;
  maxFeeMsat?: number;
  timeoutMs?: number;
  autoPay?: boolean;
  onInvoice?: (invoice: string, amountMsat: number) => void;
  onPaymentStart?: (invoice: string) => void;
  onPaymentSuccess?: (result: PaymentResult) => void;
  onPaymentFailure?: (error: Error) => void;
  onRetry?: (url: string) => void;
}
```

**Methods:**
- `get(url, config?)` - GET request
- `post(url, config?)` - POST request
- `put(url, config?)` - PUT request
- `delete(url, config?)` - DELETE request
- `patch(url, config?)` - PATCH request
- `getStoredTokens()` - Get cached L402 tokens
- `clearTokens()` - Clear token cache

### Wallet Adapters

All wallet adapters implement the `WalletAdapter` interface:

```typescript
abstract class WalletAdapter {
  abstract payInvoice(
    invoice: string,
    maxFeeMsat?: number,
    timeoutMs?: number
  ): Promise<PaymentResult>;

  abstract getInfo(): Promise<WalletInfo>;
}
```

### Types

```typescript
interface PaymentResult {
  preimage: string;
  paymentHash: string;
  amountMsat: number;
  feeMsat: number;
}

interface L402Challenge {
  macaroon: string;
  invoice: string;
  priceMsat: number;
  ttl: number;
  requestHash: string;
}
```

## Error Handling

```javascript
import { L402Error, PaymentError, WalletError } from '@l402/api-client';

try {
  const response = await client.get('/v1/echo');
} catch (error) {
  if (error instanceof PaymentError) {
    console.error('Payment failed:', error.message);
  } else if (error instanceof WalletError) {
    console.error('Wallet error:', error.message);
  } else if (error instanceof L402Error) {
    console.error('L402 error:', error.message);
  } else {
    console.error('Unexpected error:', error);
  }
}
```

## Browser Support

The library works in modern browsers and supports:
- ES2020+ features
- WebLN for browser wallet integration
- Axios for HTTP requests

For older browsers, you may need polyfills for:
- Promise
- fetch (if not using axios)
- WebCrypto (for some wallet operations)

## Node.js Support

Requires Node.js 14+ with support for:
- ES modules or CommonJS
- HTTP/HTTPS requests via axios
- WebSocket (for NWC wallet, optional)

## Development

```bash
# Clone the repository
git clone https://github.com/your-org/l402-api.git
cd l402-api/sdk-js

# Install dependencies
npm install

# Build the library
npm run build

# Run tests
npm test

# Lint code
npm run lint
```

## License

MIT License - see LICENSE file for details.
