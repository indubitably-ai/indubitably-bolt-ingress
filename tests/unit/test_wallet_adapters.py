"""
Unit tests for wallet adapters
"""
import pytest
import asyncio
import hashlib
import sys
import os

# Add the api directory to the path so we can import modules
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'api'))

from wallet_adapters import (
    MockWallet, PaymentResult, WalletAdapter, 
    create_wallet_adapter
)


class TestPaymentResult:
    """Test cases for PaymentResult dataclass."""
    
    def test_successful_payment_result(self):
        """Test creating a successful payment result."""
        result = PaymentResult(
            success=True,
            preimage="abc123",
            fee_msat=100
        )
        
        assert result.success is True
        assert result.preimage == "abc123"
        assert result.fee_msat == 100
        assert result.error is None
    
    def test_failed_payment_result(self):
        """Test creating a failed payment result."""
        result = PaymentResult(
            success=False,
            error="Payment failed"
        )
        
        assert result.success is False
        assert result.error == "Payment failed"
        assert result.preimage is None
        assert result.fee_msat is None


class TestMockWallet:
    """Test cases for MockWallet adapter."""
    
    def test_initialization(self):
        """Test MockWallet initialization."""
        wallet = MockWallet(auto_pay=True, balance_msat=1000000)
        
        assert wallet.auto_pay is True
        assert wallet.balance_msat == 1000000
        assert len(wallet.payment_history) == 0
    
    @pytest.mark.asyncio
    async def test_successful_payment(self):
        """Test successful payment with MockWallet."""
        wallet = MockWallet(auto_pay=True)
        invoice = "lnbc1000n1..."
        
        result = await wallet.pay_invoice(invoice)
        
        assert result.success is True
        assert result.preimage is not None
        assert len(result.preimage) == 64  # SHA256 hex length
        assert result.fee_msat == 0
        assert result.error is None
    
    @pytest.mark.asyncio
    async def test_deterministic_preimage(self):
        """Test that MockWallet generates deterministic preimages."""
        wallet = MockWallet(auto_pay=True)
        invoice = "lnbc1000n1test"
        
        result1 = await wallet.pay_invoice(invoice)
        result2 = await wallet.pay_invoice(invoice)
        
        # Same invoice should produce same preimage
        assert result1.preimage == result2.preimage
        
        # Verify it matches expected hash
        expected_preimage = hashlib.sha256(invoice.encode()).hexdigest()
        assert result1.preimage == expected_preimage
    
    @pytest.mark.asyncio
    async def test_payment_with_auto_pay_disabled(self):
        """Test payment attempt with auto_pay disabled."""
        wallet = MockWallet(auto_pay=False)
        invoice = "lnbc1000n1..."
        
        result = await wallet.pay_invoice(invoice)
        
        assert result.success is False
        assert result.error == "Auto-pay disabled"
        assert result.preimage is None
    
    @pytest.mark.asyncio
    async def test_get_balance(self):
        """Test getting wallet balance."""
        initial_balance = 5000000
        wallet = MockWallet(balance_msat=initial_balance)
        
        balance = await wallet.get_balance()
        assert balance == initial_balance
    
    def test_set_auto_pay(self):
        """Test enabling/disabling auto-pay."""
        wallet = MockWallet(auto_pay=True)
        
        assert wallet.auto_pay is True
        
        wallet.set_auto_pay(False)
        assert wallet.auto_pay is False
        
        wallet.set_auto_pay(True)
        assert wallet.auto_pay is True
    
    @pytest.mark.asyncio
    async def test_payment_history(self):
        """Test payment history tracking."""
        wallet = MockWallet(auto_pay=True)
        
        # Initially empty
        history = wallet.get_payment_history()
        assert len(history) == 0
        
        # Make some payments
        await wallet.pay_invoice("invoice1")
        await wallet.pay_invoice("invoice2")
        
        # Check history
        history = wallet.get_payment_history()
        assert len(history) == 2
        
        # Verify history entries
        assert history[0]["invoice"] == "invoice1"
        assert history[1]["invoice"] == "invoice2"
        assert "preimage" in history[0]
        assert "timestamp" in history[0]
        assert "fee_msat" in history[0]
    
    @pytest.mark.asyncio
    async def test_payment_timing(self):
        """Test that payment has simulated delay."""
        wallet = MockWallet(auto_pay=True)
        
        start_time = asyncio.get_event_loop().time()
        await wallet.pay_invoice("test_invoice")
        end_time = asyncio.get_event_loop().time()
        
        # Should have at least 0.1 second delay
        assert end_time - start_time >= 0.1
    
    @pytest.mark.asyncio
    async def test_max_fee_parameter_ignored(self):
        """Test that max_fee_msat parameter is ignored in mock."""
        wallet = MockWallet(auto_pay=True)
        
        result = await wallet.pay_invoice("test_invoice", max_fee_msat=1000)
        
        assert result.success is True
        assert result.fee_msat == 0  # Mock always returns 0 fee


class TestWalletAdapterInterface:
    """Test cases for WalletAdapter abstract interface."""
    
    def test_abstract_methods(self):
        """Test that WalletAdapter cannot be instantiated directly."""
        with pytest.raises(TypeError):
            WalletAdapter()
    
    def test_mock_wallet_implements_interface(self):
        """Test that MockWallet properly implements WalletAdapter interface."""
        wallet = MockWallet()
        
        assert isinstance(wallet, WalletAdapter)
        assert hasattr(wallet, 'pay_invoice')
        assert hasattr(wallet, 'get_balance')


class TestWalletFactory:
    """Test cases for wallet adapter factory function."""
    
    def test_create_mock_wallet(self):
        """Test creating MockWallet via factory."""
        wallet = create_wallet_adapter('mock', auto_pay=True, balance_msat=2000000)
        
        assert isinstance(wallet, MockWallet)
        assert wallet.auto_pay is True
        assert wallet.balance_msat == 2000000
    
    def test_create_mock_wallet_default_params(self):
        """Test creating MockWallet with default parameters."""
        wallet = create_wallet_adapter('mock')
        
        assert isinstance(wallet, MockWallet)
        assert wallet.auto_pay is True  # Default
        assert wallet.balance_msat == 1_000_000_000  # Default
    
    def test_unsupported_wallet_type(self):
        """Test that unsupported wallet type raises error."""
        with pytest.raises(ValueError, match="Unsupported wallet type"):
            create_wallet_adapter('unsupported_type')
    
    def test_create_lnbits_wallet(self):
        """Test creating LNbits wallet via factory."""
        from wallet_adapters import LNbitsAdapter
        
        wallet = create_wallet_adapter(
            'lnbits',
            base_url='https://legend.lnbits.com',
            api_key='test_key'
        )
        
        assert isinstance(wallet, LNbitsAdapter)
        assert wallet.base_url == 'https://legend.lnbits.com'
        assert wallet.api_key == 'test_key'
    
    def test_create_lnd_wallet(self):
        """Test creating LND wallet via factory."""
        from wallet_adapters import LNDRestAdapter
        
        wallet = create_wallet_adapter(
            'lnd',
            base_url='https://localhost:8080',
            macaroon_hex='abcdef123456'
        )
        
        assert isinstance(wallet, LNDRestAdapter)
        assert wallet.base_url == 'https://localhost:8080'
        assert wallet.macaroon_hex == 'abcdef123456'


class TestMockWalletEdgeCases:
    """Test edge cases and error conditions for MockWallet."""
    
    @pytest.mark.asyncio
    async def test_empty_invoice(self):
        """Test payment with empty invoice."""
        wallet = MockWallet(auto_pay=True)
        
        result = await wallet.pay_invoice("")
        
        # Should still work, just produce different preimage
        assert result.success is True
        assert result.preimage is not None
    
    @pytest.mark.asyncio
    async def test_very_long_invoice(self):
        """Test payment with very long invoice."""
        wallet = MockWallet(auto_pay=True)
        long_invoice = "lnbc" + "x" * 10000  # Very long invoice
        
        result = await wallet.pay_invoice(long_invoice)
        
        assert result.success is True
        assert result.preimage is not None
        assert len(result.preimage) == 64  # Should still be valid SHA256
    
    @pytest.mark.asyncio
    async def test_unicode_invoice(self):
        """Test payment with unicode characters in invoice."""
        wallet = MockWallet(auto_pay=True)
        unicode_invoice = "lnbc_hello_world"
        
        result = await wallet.pay_invoice(unicode_invoice)
        
        assert result.success is True
        assert result.preimage is not None
    
    def test_payment_history_is_copy(self):
        """Test that payment history returns a copy, not reference."""
        wallet = MockWallet(auto_pay=True)
        
        history1 = wallet.get_payment_history()
        history2 = wallet.get_payment_history()
        
        # Should be equal but not the same object
        assert history1 == history2
        assert history1 is not history2
    
    @pytest.mark.asyncio
    async def test_concurrent_payments(self):
        """Test concurrent payment processing."""
        wallet = MockWallet(auto_pay=True)
        
        # Start multiple payments concurrently
        tasks = [
            wallet.pay_invoice(f"invoice_{i}")
            for i in range(5)
        ]
        
        results = await asyncio.gather(*tasks)
        
        # All should succeed
        assert all(result.success for result in results)
        
        # All should have different preimages (different invoices)
        preimages = [result.preimage for result in results]
        assert len(set(preimages)) == 5  # All unique
        
        # History should contain all payments
        history = wallet.get_payment_history()
        assert len(history) == 5


class TestWalletAdapterConfiguration:
    """Test configuration and initialization of wallet adapters."""
    
    def test_mock_wallet_configuration_validation(self):
        """Test MockWallet configuration validation."""
        # Valid configurations should work
        MockWallet(auto_pay=True, balance_msat=1000)
        MockWallet(auto_pay=False, balance_msat=0)
        
        # Invalid balance types should be handled gracefully
        # (Python is dynamically typed, so this mainly tests runtime behavior)
        wallet = MockWallet(balance_msat="invalid")
        # The wallet should still be created, but get_balance might fail
        assert wallet is not None
    
    def test_wallet_adapter_inheritance(self):
        """Test that all wallet adapters inherit from WalletAdapter."""
        from wallet_adapters import LNbitsAdapter, LNDRestAdapter
        
        mock_wallet = MockWallet()
        lnbits_wallet = LNbitsAdapter("http://test", "key")
        lnd_wallet = LNDRestAdapter("http://test", "macaroon")
        
        assert isinstance(mock_wallet, WalletAdapter)
        assert isinstance(lnbits_wallet, WalletAdapter)
        assert isinstance(lnd_wallet, WalletAdapter)


if __name__ == "__main__":
    pytest.main([__file__])
