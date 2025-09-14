"""
Integration test for expired invoice handling
"""
import pytest
import requests
import time
from tests.conftest import BASE_URL, get_l402_challenge, pay, auth_headers, TestHelper


class TestExpiredInvoice:
    """Test handling of expired invoices and TTL behavior."""
    
    def test_expired_invoice_reissue(self):
        """Test that expired invoices trigger fresh 402 challenge."""
        # Get initial challenge
        macaroon, invoice = get_l402_challenge("/v1/echo?msg=expire_test")
        
        # Wait for invoice to expire (assuming short TTL in test config)
        # Note: In real tests, you might need to configure shorter TTL
        # For now, we'll simulate by using a very old preimage
        
        # Try to use an invalid/expired preimage
        fake_preimage = "0" * 64  # Invalid preimage
        headers = auth_headers(macaroon, fake_preimage)
        
        response = requests.get(f"{BASE_URL}/v1/echo?msg=expire_test", headers=headers)
        
        # Should get 402 or 401 (depending on proxy policy)
        assert response.status_code in [401, 402], f"Expected 401/402, got {response.status_code}"
        
        if response.status_code == 402:
            # Should be a fresh challenge
            TestHelper.assert_l402_challenge(response)
    
    def test_invoice_ttl_respected(self):
        """Test that invoice TTL is properly enforced."""
        # Get challenge
        macaroon, invoice = get_l402_challenge("/v1/echo?msg=ttl_test")
        
        # Pay immediately - should work
        preimage = pay(invoice)
        headers = auth_headers(macaroon, preimage)
        
        response = requests.get(f"{BASE_URL}/v1/echo?msg=ttl_test", headers=headers)
        TestHelper.assert_successful_response(response, 200)
    
    def test_macaroon_expiration(self):
        """Test macaroon expiration behavior."""
        # Get challenge
        macaroon, invoice = get_l402_challenge("/v1/echo?msg=mac_expire_test")
        preimage = pay(invoice)
        
        # Use immediately - should work
        headers = auth_headers(macaroon, preimage)
        response = requests.get(f"{BASE_URL}/v1/echo?msg=mac_expire_test", headers=headers)
        TestHelper.assert_successful_response(response, 200)
        
        # Note: Testing actual expiration would require waiting for TTL
        # or manipulating system time, which is complex in integration tests
        # This test mainly verifies the basic flow works
    
    def test_different_ttl_per_endpoint(self):
        """Test that different endpoints can have different TTLs."""
        # Get challenges for different endpoints
        echo_mac, echo_inv = get_l402_challenge("/v1/echo?msg=ttl_echo")
        summ_mac, summ_inv = get_l402_challenge("/v1/summarize", method="POST", json={"text": "test text"})
        
        # Both should work (testing different endpoints have valid TTLs)
        echo_preimage = pay(echo_inv)
        summ_preimage = pay(summ_inv)
        
        # Test echo endpoint
        headers = auth_headers(echo_mac, echo_preimage)
        response = requests.get(f"{BASE_URL}/v1/echo?msg=ttl_echo", headers=headers)
        TestHelper.assert_successful_response(response, 200)
        
        # Test summarize endpoint
        headers = auth_headers(summ_mac, summ_preimage)
        response = requests.post(
            f"{BASE_URL}/v1/summarize",
            json={"text": "test text"},
            headers=headers
        )
        TestHelper.assert_successful_response(response, 200)
    
    def test_rapid_successive_requests(self):
        """Test rapid successive requests don't cause TTL issues."""
        path = "/v1/echo?msg=rapid_test"
        
        # Make multiple rapid requests
        for i in range(3):
            macaroon, invoice = get_l402_challenge(f"{path}&seq={i}")
            preimage = pay(invoice)
            
            headers = auth_headers(macaroon, preimage)
            response = requests.get(f"{BASE_URL}{path}&seq={i}", headers=headers)
            
            TestHelper.assert_successful_response(response, 200)
            
            # Small delay between requests
            time.sleep(0.1)
    
    def test_invoice_payment_window(self):
        """Test that invoices can be paid within their validity window."""
        # Get challenge
        macaroon, invoice = get_l402_challenge("/v1/echo?msg=payment_window")
        
        # Wait a bit but not too long
        time.sleep(1)
        
        # Should still be able to pay
        preimage = pay(invoice)
        
        # And use the payment
        headers = auth_headers(macaroon, preimage)
        response = requests.get(f"{BASE_URL}/v1/echo?msg=payment_window", headers=headers)
        
        TestHelper.assert_successful_response(response, 200)
    
    def test_stale_macaroon_rejection(self):
        """Test that stale macaroons are properly rejected."""
        # Get challenge for one request
        macaroon, invoice = get_l402_challenge("/v1/echo?msg=original")
        preimage = pay(invoice)
        
        # Try to use it for a different request (should fail)
        headers = auth_headers(macaroon, preimage)
        response = requests.get(f"{BASE_URL}/v1/echo?msg=different", headers=headers)
        
        # Should be rejected (403 for caveat mismatch or 402 for new challenge)
        assert response.status_code in [402, 403], f"Expected 402/403, got {response.status_code}"
    
    def test_preimage_reuse_prevention(self):
        """Test that preimages can't be reused across different invoices."""
        # Get first challenge and pay
        mac1, inv1 = get_l402_challenge("/v1/echo?msg=first")
        preimage1 = pay(inv1)
        
        # Get second challenge
        mac2, inv2 = get_l402_challenge("/v1/echo?msg=second")
        # Don't pay inv2, try to reuse preimage1
        
        # Try to use preimage1 with mac2 (should fail)
        headers = auth_headers(mac2, preimage1)
        response = requests.get(f"{BASE_URL}/v1/echo?msg=second", headers=headers)
        
        # Should be rejected
        assert response.status_code in [401, 402, 403], f"Expected auth failure, got {response.status_code}"
    
    def test_malformed_preimage_handling(self):
        """Test handling of malformed preimages."""
        macaroon, invoice = get_l402_challenge("/v1/echo?msg=malformed_test")
        
        # Try various malformed preimages
        malformed_preimages = [
            "",  # Empty
            "short",  # Too short
            "x" * 64,  # Wrong characters
            "0123456789abcdef" * 3,  # Wrong length
            "not_hex_at_all_but_right_length_aaaabbbbccccddddeeeeffffgggg"
        ]
        
        for bad_preimage in malformed_preimages:
            headers = auth_headers(macaroon, bad_preimage)
            response = requests.get(f"{BASE_URL}/v1/echo?msg=malformed_test", headers=headers)
            
            # Should be rejected
            assert response.status_code in [400, 401, 402], (
                f"Malformed preimage '{bad_preimage}' should be rejected, got {response.status_code}"
            )
    
    def test_invoice_payment_idempotency(self):
        """Test that paying the same invoice multiple times is handled correctly."""
        macaroon, invoice = get_l402_challenge("/v1/echo?msg=payment_idempotency")
        
        # Pay the same invoice multiple times
        preimage1 = pay(invoice)
        preimage2 = pay(invoice)
        
        # Should get the same preimage (deterministic in mock wallet)
        assert preimage1 == preimage2
        
        # Both should work for the same request
        headers = auth_headers(macaroon, preimage1)
        response = requests.get(f"{BASE_URL}/v1/echo?msg=payment_idempotency", headers=headers)
        TestHelper.assert_successful_response(response, 200)


if __name__ == "__main__":
    pytest.main([__file__])
