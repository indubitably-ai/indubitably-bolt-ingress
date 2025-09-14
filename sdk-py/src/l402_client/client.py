"""
L402 HTTP Client with automatic payment handling
"""

import asyncio
import re
import uuid
from typing import Dict, Any, Optional, Callable, Union
from urllib.parse import urljoin

import httpx
from pydantic import BaseModel

from .exceptions import L402Error, PaymentError, AuthenticationError
from .wallets import WalletAdapter, PaymentResult


class L402Challenge:
    """Represents an L402 payment challenge from a 402 response"""
    
    def __init__(self, macaroon: str, invoice: str, price_msat: int, 
                 ttl: int, request_hash: str):
        self.macaroon = macaroon
        self.invoice = invoice
        self.price_msat = price_msat
        self.ttl = ttl
        self.request_hash = request_hash


class L402Token:
    """Represents an L402 authorization token"""
    
    def __init__(self, macaroon: str, preimage: str):
        self.macaroon = macaroon
        self.preimage = preimage
    
    def to_header_value(self) -> str:
        """Convert to Authorization header value"""
        return f"L402 {self.macaroon}:{self.preimage}"


class IndubitablyBoltIngress:
    """HTTP client with automatic L402 payment handling"""
    
    def __init__(
        self,
        base_url: str,
        wallet: WalletAdapter,
        max_fee_msat: Optional[int] = None,
        timeout_ms: Optional[int] = 30000,
        auto_pay: bool = True,
        on_invoice: Optional[Callable[[str, int], None]] = None,
        on_payment_start: Optional[Callable[[str], None]] = None,
        on_payment_success: Optional[Callable[[PaymentResult], None]] = None,
        on_payment_failure: Optional[Callable[[Exception], None]] = None,
        on_retry: Optional[Callable[[str], None]] = None,
    ):
        """
        Initialize L402 client
        
        Args:
            base_url: Base URL for the API
            wallet: Wallet adapter for payments
            max_fee_msat: Maximum fee to pay per request
            timeout_ms: Request timeout in milliseconds
            auto_pay: Automatically pay invoices on 402 responses
            on_invoice: Callback when invoice is received (invoice, amount_msat)
            on_payment_start: Callback when payment starts (invoice)
            on_payment_success: Callback when payment succeeds (PaymentResult)
            on_payment_failure: Callback when payment fails (Exception)
            on_retry: Callback when retrying request (url)
        """
        self.base_url = base_url.rstrip('/')
        self.wallet = wallet
        self.max_fee_msat = max_fee_msat
        self.timeout_ms = timeout_ms
        self.auto_pay = auto_pay
        
        # Event callbacks
        self.on_invoice = on_invoice
        self.on_payment_start = on_payment_start
        self.on_payment_success = on_payment_success
        self.on_payment_failure = on_payment_failure
        self.on_retry = on_retry
        
        # HTTP client
        self.client = httpx.AsyncClient(
            timeout=httpx.Timeout(timeout_ms / 1000.0 if timeout_ms else 30.0),
            follow_redirects=True
        )
        
        # Token storage (in-memory for now)
        self.tokens: Dict[str, L402Token] = {}
    
    def _parse_l402_challenge(self, www_authenticate: str) -> L402Challenge:
        """Parse WWW-Authenticate header for L402 challenge"""
        
        # Parse L402 challenge format:
        # L402 macaroon="...", invoice="lnbc...", price_msat=5000, ttl=120, request_hash="..."
        
        if not www_authenticate.startswith('L402 '):
            raise AuthenticationError("Invalid L402 challenge format")
        
        challenge_str = www_authenticate[5:]  # Remove "L402 " prefix
        
        # Extract parameters using regex
        params = {}
        
        # Extract quoted parameters
        for match in re.finditer(r'(\w+)="([^"]*)"', challenge_str):
            params[match.group(1)] = match.group(2)
        
        # Extract numeric parameters
        for match in re.finditer(r'(\w+)=(\d+)', challenge_str):
            params[match.group(1)] = int(match.group(2))
        
        # Validate required parameters
        required = ['macaroon', 'invoice', 'price_msat', 'ttl', 'request_hash']
        for param in required:
            if param not in params:
                raise AuthenticationError(f"Missing required parameter: {param}")
        
        return L402Challenge(
            macaroon=params['macaroon'],
            invoice=params['invoice'],
            price_msat=params['price_msat'],
            ttl=params['ttl'],
            request_hash=params['request_hash']
        )
    
    async def _handle_402_response(self, response: httpx.Response, 
                                  request_url: str) -> L402Token:
        """Handle 402 Payment Required response"""
        
        www_authenticate = response.headers.get('WWW-Authenticate')
        if not www_authenticate:
            raise AuthenticationError("402 response missing WWW-Authenticate header")
        
        # Parse challenge
        challenge = self._parse_l402_challenge(www_authenticate)
        
        # Fire invoice callback
        if self.on_invoice:
            self.on_invoice(challenge.invoice, challenge.price_msat)
        
        if not self.auto_pay:
            raise PaymentError("Auto-pay disabled, manual payment required")
        
        # Check fee limit
        if self.max_fee_msat and challenge.price_msat > self.max_fee_msat:
            raise PaymentError(
                f"Price {challenge.price_msat} msat exceeds max fee {self.max_fee_msat} msat"
            )
        
        # Fire payment start callback
        if self.on_payment_start:
            self.on_payment_start(challenge.invoice)
        
        try:
            # Pay the invoice
            payment_result = await self.wallet.pay_invoice(
                challenge.invoice,
                max_fee_msat=self.max_fee_msat,
                timeout_ms=self.timeout_ms
            )
            
            # Fire payment success callback
            if self.on_payment_success:
                self.on_payment_success(payment_result)
            
            # Create L402 token
            token = L402Token(challenge.macaroon, payment_result.preimage)
            
            # Store token for future use (keyed by request hash)
            self.tokens[challenge.request_hash] = token
            
            return token
            
        except Exception as e:
            # Fire payment failure callback
            if self.on_payment_failure:
                self.on_payment_failure(e)
            raise
    
    async def _make_request(
        self,
        method: str,
        url: str,
        headers: Optional[Dict[str, str]] = None,
        **kwargs
    ) -> httpx.Response:
        """Make HTTP request with L402 handling"""
        
        full_url = urljoin(self.base_url, url)
        request_headers = headers or {}
        
        # Add idempotency key if not present
        if 'Idempotency-Key' not in request_headers:
            request_headers['Idempotency-Key'] = str(uuid.uuid4())
        
        # First attempt
        response = await self.client.request(
            method, full_url, headers=request_headers, **kwargs
        )
        
        # Handle 402 Payment Required
        if response.status_code == 402:
            try:
                # Get payment token
                token = await self._handle_402_response(response, full_url)
                
                # Add authorization header
                request_headers['Authorization'] = token.to_header_value()
                
                # Fire retry callback
                if self.on_retry:
                    self.on_retry(full_url)
                
                # Retry request with payment
                response = await self.client.request(
                    method, full_url, headers=request_headers, **kwargs
                )
                
            except Exception as e:
                raise PaymentError(f"Failed to handle L402 payment: {e}")
        
        return response
    
    async def get(self, url: str, **kwargs) -> httpx.Response:
        """Make GET request"""
        return await self._make_request('GET', url, **kwargs)
    
    async def post(self, url: str, **kwargs) -> httpx.Response:
        """Make POST request"""
        return await self._make_request('POST', url, **kwargs)
    
    async def put(self, url: str, **kwargs) -> httpx.Response:
        """Make PUT request"""
        return await self._make_request('PUT', url, **kwargs)
    
    async def delete(self, url: str, **kwargs) -> httpx.Response:
        """Make DELETE request"""
        return await self._make_request('DELETE', url, **kwargs)
    
    async def patch(self, url: str, **kwargs) -> httpx.Response:
        """Make PATCH request"""
        return await self._make_request('PATCH', url, **kwargs)
    
    async def close(self):
        """Close the HTTP client"""
        await self.client.aclose()
    
    async def __aenter__(self):
        """Async context manager entry"""
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit"""
        await self.close()


# Convenience functions for common usage patterns

async def get_with_payment(
    url: str,
    wallet: WalletAdapter,
    max_fee_msat: Optional[int] = None,
    **kwargs
) -> httpx.Response:
    """Simple GET request with automatic L402 payment"""
    async with IndubitablyBoltIngress(url, wallet, max_fee_msat=max_fee_msat) as client:
        return await client.get('/', **kwargs)


async def post_with_payment(
    url: str,
    wallet: WalletAdapter,
    max_fee_msat: Optional[int] = None,
    **kwargs
) -> httpx.Response:
    """Simple POST request with automatic L402 payment"""
    async with IndubitablyBoltIngress(url, wallet, max_fee_msat=max_fee_msat) as client:
        return await client.post('/', **kwargs)
