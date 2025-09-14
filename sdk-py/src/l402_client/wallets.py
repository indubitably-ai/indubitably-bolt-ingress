"""
Wallet Adapters for L402 Client
"""

import asyncio
import json
import uuid
from abc import ABC, abstractmethod
from typing import Dict, Any, Optional
from urllib.parse import urljoin

import httpx

from .exceptions import WalletError, PaymentError, InvoiceError


class PaymentResult:
    """Result of a Lightning payment"""
    
    def __init__(self, preimage: str, payment_hash: str, amount_msat: int, fee_msat: int = 0):
        self.preimage = preimage
        self.payment_hash = payment_hash
        self.amount_msat = amount_msat
        self.fee_msat = fee_msat


class WalletAdapter(ABC):
    """Abstract base class for wallet adapters"""
    
    @abstractmethod
    async def pay_invoice(self, invoice: str, max_fee_msat: Optional[int] = None, 
                         timeout_ms: Optional[int] = None) -> PaymentResult:
        """
        Pay a Lightning invoice
        
        Args:
            invoice: BOLT11 invoice string
            max_fee_msat: Maximum fee to pay in millisatoshis
            timeout_ms: Payment timeout in milliseconds
            
        Returns:
            PaymentResult with preimage and payment details
            
        Raises:
            PaymentError: If payment fails
        """
        pass
    
    @abstractmethod
    async def get_info(self) -> Dict[str, Any]:
        """Get wallet information"""
        pass


class MockWallet(WalletAdapter):
    """Mock wallet for testing and development"""
    
    def __init__(self, auto_pay: bool = True, fail_rate: float = 0.0):
        """
        Initialize mock wallet
        
        Args:
            auto_pay: If True, automatically "pay" all invoices
            fail_rate: Rate of payment failures (0.0 to 1.0)
        """
        self.auto_pay = auto_pay
        self.fail_rate = fail_rate
        self.payments: Dict[str, PaymentResult] = {}
    
    async def pay_invoice(self, invoice: str, max_fee_msat: Optional[int] = None,
                         timeout_ms: Optional[int] = None) -> PaymentResult:
        """Mock payment - generates fake preimage"""
        
        if not self.auto_pay:
            raise PaymentError("Mock wallet configured not to pay")
        
        # Simulate random failures
        import random
        if random.random() < self.fail_rate:
            raise PaymentError("Mock payment failed (simulated)")
        
        # Simulate payment delay
        await asyncio.sleep(0.1)
        
        # Generate mock payment result
        payment_hash = f"mock_hash_{len(self.payments):04d}"
        preimage = f"mock_preimage_{len(self.payments):04d}"
        amount_msat = 3000  # Mock amount
        
        result = PaymentResult(
            preimage=preimage,
            payment_hash=payment_hash,
            amount_msat=amount_msat,
            fee_msat=0
        )
        
        self.payments[payment_hash] = result
        return result
    
    async def get_info(self) -> Dict[str, Any]:
        """Get mock wallet info"""
        return {
            "type": "mock",
            "auto_pay": self.auto_pay,
            "fail_rate": self.fail_rate,
            "payments_count": len(self.payments)
        }


class LNbitsWallet(WalletAdapter):
    """LNbits wallet adapter"""
    
    def __init__(self, base_url: str, api_key: str):
        """
        Initialize LNbits wallet
        
        Args:
            base_url: LNbits instance URL
            api_key: LNbits API key (invoice/read key)
        """
        self.base_url = base_url.rstrip('/')
        self.api_key = api_key
        self.client = httpx.AsyncClient(
            headers={"X-Api-Key": api_key},
            timeout=30.0
        )
    
    async def pay_invoice(self, invoice: str, max_fee_msat: Optional[int] = None,
                         timeout_ms: Optional[int] = None) -> PaymentResult:
        """Pay invoice via LNbits"""
        
        try:
            # Create payment
            payment_data = {"out": True, "bolt11": invoice}
            
            response = await self.client.post(
                f"{self.base_url}/api/v1/payments",
                json=payment_data
            )
            response.raise_for_status()
            
            payment_info = response.json()
            payment_hash = payment_info["payment_hash"]
            
            # Poll for payment completion
            max_attempts = (timeout_ms or 30000) // 1000  # Convert to seconds
            for _ in range(max_attempts):
                check_response = await self.client.get(
                    f"{self.base_url}/api/v1/payments/{payment_hash}"
                )
                check_response.raise_for_status()
                
                payment_status = check_response.json()
                
                if payment_status["paid"]:
                    return PaymentResult(
                        preimage=payment_status["preimage"],
                        payment_hash=payment_hash,
                        amount_msat=payment_status["amount"] * 1000,
                        fee_msat=payment_status.get("fee", 0) * 1000
                    )
                
                await asyncio.sleep(1)
            
            raise PaymentError("Payment timeout")
            
        except httpx.HTTPError as e:
            raise PaymentError(f"LNbits payment failed: {e}")
        except Exception as e:
            raise WalletError(f"Unexpected error: {e}")
    
    async def get_info(self) -> Dict[str, Any]:
        """Get LNbits wallet info"""
        try:
            response = await self.client.get(f"{self.base_url}/api/v1/wallet")
            response.raise_for_status()
            wallet_info = response.json()
            
            return {
                "type": "lnbits",
                "base_url": self.base_url,
                "name": wallet_info.get("name", "Unknown"),
                "balance_msat": wallet_info.get("balance", 0) * 1000
            }
        except Exception as e:
            raise WalletError(f"Failed to get wallet info: {e}")


class LNDWallet(WalletAdapter):
    """LND wallet adapter (requires grpcio)"""
    
    def __init__(self, host: str, macaroon_path: str, tls_cert_path: str):
        """
        Initialize LND wallet
        
        Args:
            host: LND host:port
            macaroon_path: Path to admin.macaroon file
            tls_cert_path: Path to tls.cert file
        """
        self.host = host
        self.macaroon_path = macaroon_path
        self.tls_cert_path = tls_cert_path
        self._stub = None
    
    def _get_stub(self):
        """Get LND gRPC stub (lazy initialization)"""
        if self._stub is not None:
            return self._stub
        
        try:
            import grpc
            
            # Read credentials
            with open(self.tls_cert_path, 'rb') as f:
                tls_cert = f.read()
            
            with open(self.macaroon_path, 'rb') as f:
                macaroon = f.read().hex()
            
            # Create credentials
            cert_credentials = grpc.ssl_channel_credentials(tls_cert)
            auth_credentials = grpc.metadata_call_credentials(
                lambda context, callback: callback([('macaroon', macaroon)], None)
            )
            combined_credentials = grpc.composite_channel_credentials(
                cert_credentials, auth_credentials
            )
            
            # Create channel and stub
            channel = grpc.secure_channel(self.host, combined_credentials)
            
            # Import LND stubs (would need to be generated from .proto files)
            # For now, raise an error indicating this needs implementation
            raise NotImplementedError(
                "LND gRPC stubs not implemented. "
                "Generate from LND .proto files or use LNbits/mock wallet."
            )
            
        except ImportError:
            raise WalletError(
                "grpcio not installed. Install with: pip install l402-api-client[lnd]"
            )
        except Exception as e:
            raise WalletError(f"Failed to connect to LND: {e}")
    
    async def pay_invoice(self, invoice: str, max_fee_msat: Optional[int] = None,
                         timeout_ms: Optional[int] = None) -> PaymentResult:
        """Pay invoice via LND"""
        # This would use the LND gRPC API
        raise NotImplementedError("LND wallet not fully implemented yet")
    
    async def get_info(self) -> Dict[str, Any]:
        """Get LND wallet info"""
        return {
            "type": "lnd",
            "host": self.host,
            "status": "not_implemented"
        }
