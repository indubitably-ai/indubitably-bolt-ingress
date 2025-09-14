"""
Wallet adapters for L402 API testing and development
"""
import hashlib
import asyncio
import aiohttp
from abc import ABC, abstractmethod
from typing import Optional, Dict, Any
from dataclasses import dataclass


@dataclass
class PaymentResult:
    """Result of a Lightning payment attempt."""
    success: bool
    preimage: Optional[str] = None
    error: Optional[str] = None
    fee_msat: Optional[int] = None


class WalletAdapter(ABC):
    """Abstract base class for Lightning wallet adapters."""
    
    @abstractmethod
    async def pay_invoice(self, invoice: str, max_fee_msat: Optional[int] = None) -> PaymentResult:
        """
        Pay a Lightning invoice.
        
        Args:
            invoice: Lightning invoice (BOLT11)
            max_fee_msat: Maximum fee to pay in millisatoshis
            
        Returns:
            Payment result with preimage if successful
        """
        pass
    
    @abstractmethod
    async def get_balance(self) -> int:
        """
        Get wallet balance in millisatoshis.
        
        Returns:
            Balance in millisatoshis
        """
        pass


class MockWallet(WalletAdapter):
    """Mock wallet adapter for testing and development."""
    
    def __init__(self, auto_pay: bool = True, balance_msat: int = 1_000_000_000):
        """
        Initialize mock wallet.
        
        Args:
            auto_pay: Whether to automatically pay invoices
            balance_msat: Initial balance in millisatoshis
        """
        self.auto_pay = auto_pay
        self.balance_msat = balance_msat
        self.payment_history: list[Dict[str, Any]] = []
    
    async def pay_invoice(self, invoice: str, max_fee_msat: Optional[int] = None) -> PaymentResult:
        """
        Mock payment that generates deterministic preimages.
        
        Args:
            invoice: Lightning invoice
            max_fee_msat: Maximum fee (ignored in mock)
            
        Returns:
            Payment result with deterministic preimage
        """
        if not self.auto_pay:
            return PaymentResult(
                success=False,
                error="Auto-pay disabled"
            )
        
        # Generate deterministic preimage based on invoice
        preimage = hashlib.sha256(invoice.encode()).hexdigest()
        
        # Simulate payment delay
        await asyncio.sleep(0.1)
        
        # Record payment
        payment_record = {
            'invoice': invoice,
            'preimage': preimage,
            'fee_msat': 0,
            'timestamp': asyncio.get_event_loop().time()
        }
        self.payment_history.append(payment_record)
        
        return PaymentResult(
            success=True,
            preimage=preimage,
            fee_msat=0
        )
    
    async def get_balance(self) -> int:
        """Get mock balance."""
        return self.balance_msat
    
    def set_auto_pay(self, enabled: bool):
        """Enable or disable automatic payments."""
        self.auto_pay = enabled
    
    def get_payment_history(self) -> list[Dict[str, Any]]:
        """Get payment history for testing."""
        return self.payment_history.copy()


class LNbitsAdapter(WalletAdapter):
    """LNbits wallet adapter for real Lightning payments."""
    
    def __init__(self, base_url: str, api_key: str, timeout: int = 30):
        """
        Initialize LNbits adapter.
        
        Args:
            base_url: LNbits instance URL
            api_key: LNbits invoice/read API key
            timeout: Request timeout in seconds
        """
        self.base_url = base_url.rstrip('/')
        self.api_key = api_key
        self.timeout = timeout
        self._session: Optional[aiohttp.ClientSession] = None
    
    async def _get_session(self) -> aiohttp.ClientSession:
        """Get or create HTTP session."""
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=self.timeout),
                headers={'X-Api-Key': self.api_key}
            )
        return self._session
    
    async def pay_invoice(self, invoice: str, max_fee_msat: Optional[int] = None) -> PaymentResult:
        """
        Pay invoice via LNbits.
        
        Args:
            invoice: Lightning invoice
            max_fee_msat: Maximum fee to pay
            
        Returns:
            Payment result
        """
        session = await self._get_session()
        
        try:
            # Create payment
            payment_data = {'out': True, 'bolt11': invoice}
            
            async with session.post(
                f"{self.base_url}/api/v1/payments",
                json=payment_data
            ) as response:
                if response.status != 201:
                    error_text = await response.text()
                    return PaymentResult(
                        success=False,
                        error=f"LNbits payment failed: {error_text}"
                    )
                
                result = await response.json()
                payment_hash = result.get('payment_hash')
                
                if not payment_hash:
                    return PaymentResult(
                        success=False,
                        error="No payment hash returned"
                    )
            
            # Check payment status
            async with session.get(
                f"{self.base_url}/api/v1/payments/{payment_hash}"
            ) as response:
                if response.status != 200:
                    return PaymentResult(
                        success=False,
                        error="Failed to check payment status"
                    )
                
                payment_info = await response.json()
                
                if payment_info.get('paid'):
                    return PaymentResult(
                        success=True,
                        preimage=payment_info.get('preimage'),
                        fee_msat=payment_info.get('fee_msat', 0)
                    )
                else:
                    return PaymentResult(
                        success=False,
                        error="Payment not completed"
                    )
        
        except asyncio.TimeoutError:
            return PaymentResult(
                success=False,
                error="Payment timeout"
            )
        except Exception as e:
            return PaymentResult(
                success=False,
                error=f"Payment error: {str(e)}"
            )
    
    async def get_balance(self) -> int:
        """Get wallet balance from LNbits."""
        session = await self._get_session()
        
        try:
            async with session.get(f"{self.base_url}/api/v1/wallet") as response:
                if response.status != 200:
                    raise Exception(f"Failed to get balance: {response.status}")
                
                wallet_info = await response.json()
                return wallet_info.get('balance', 0)
        
        except Exception as e:
            raise Exception(f"Balance check failed: {str(e)}")
    
    async def close(self):
        """Close HTTP session."""
        if self._session and not self._session.closed:
            await self._session.close()


class LNDRestAdapter(WalletAdapter):
    """LND REST API adapter for Lightning payments."""
    
    def __init__(self, base_url: str, macaroon_hex: str, cert_path: Optional[str] = None):
        """
        Initialize LND REST adapter.
        
        Args:
            base_url: LND REST API URL
            macaroon_hex: Admin macaroon in hex format
            cert_path: Path to TLS certificate (optional for localhost)
        """
        self.base_url = base_url.rstrip('/')
        self.macaroon_hex = macaroon_hex
        self.cert_path = cert_path
        self._session: Optional[aiohttp.ClientSession] = None
    
    async def _get_session(self) -> aiohttp.ClientSession:
        """Get or create HTTP session with LND authentication."""
        if self._session is None or self._session.closed:
            headers = {'Grpc-Metadata-macaroon': self.macaroon_hex}
            
            # Configure SSL context if cert provided
            ssl_context = None
            if self.cert_path:
                import ssl
                ssl_context = ssl.create_default_context()
                ssl_context.load_verify_locations(self.cert_path)
            
            connector = aiohttp.TCPConnector(ssl=ssl_context)
            self._session = aiohttp.ClientSession(
                headers=headers,
                connector=connector,
                timeout=aiohttp.ClientTimeout(total=30)
            )
        
        return self._session
    
    async def pay_invoice(self, invoice: str, max_fee_msat: Optional[int] = None) -> PaymentResult:
        """
        Pay invoice via LND REST API.
        
        Args:
            invoice: Lightning invoice
            max_fee_msat: Maximum fee to pay
            
        Returns:
            Payment result
        """
        session = await self._get_session()
        
        try:
            payment_data = {
                'payment_request': invoice,
                'timeout_seconds': 60
            }
            
            if max_fee_msat:
                payment_data['fee_limit_msat'] = max_fee_msat
            
            async with session.post(
                f"{self.base_url}/v1/channels/transactions",
                json=payment_data
            ) as response:
                if response.status != 200:
                    error_text = await response.text()
                    return PaymentResult(
                        success=False,
                        error=f"LND payment failed: {error_text}"
                    )
                
                result = await response.json()
                
                if result.get('payment_error'):
                    return PaymentResult(
                        success=False,
                        error=result['payment_error']
                    )
                
                return PaymentResult(
                    success=True,
                    preimage=result.get('payment_preimage'),
                    fee_msat=result.get('payment_route', {}).get('total_fees_msat', 0)
                )
        
        except Exception as e:
            return PaymentResult(
                success=False,
                error=f"LND payment error: {str(e)}"
            )
    
    async def get_balance(self) -> int:
        """Get channel balance from LND."""
        session = await self._get_session()
        
        try:
            async with session.get(f"{self.base_url}/v1/balance/channels") as response:
                if response.status != 200:
                    raise Exception(f"Failed to get balance: {response.status}")
                
                balance_info = await response.json()
                return int(balance_info.get('balance', 0)) * 1000  # Convert to msat
        
        except Exception as e:
            raise Exception(f"Balance check failed: {str(e)}")
    
    async def close(self):
        """Close HTTP session."""
        if self._session and not self._session.closed:
            await self._session.close()


# Factory function for creating wallet adapters
def create_wallet_adapter(wallet_type: str, **kwargs) -> WalletAdapter:
    """
    Create a wallet adapter of the specified type.
    
    Args:
        wallet_type: Type of wallet ('mock', 'lnbits', 'lnd')
        **kwargs: Wallet-specific configuration
        
    Returns:
        Configured wallet adapter
        
    Raises:
        ValueError: If wallet type is not supported
    """
    if wallet_type == 'mock':
        return MockWallet(**kwargs)
    elif wallet_type == 'lnbits':
        return LNbitsAdapter(**kwargs)
    elif wallet_type == 'lnd':
        return LNDRestAdapter(**kwargs)
    else:
        raise ValueError(f"Unsupported wallet type: {wallet_type}")
