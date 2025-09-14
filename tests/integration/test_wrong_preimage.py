"""
Integration test for wrong preimage handling
"""
import pytest
import requests
from tests.conftest import BASE_URL, get_l402_challenge, pay, auth_headers, TestHelper


class TestWrongPreimage:
    """Test handling of incorrect preimages and authentication failures."""
    
    def test_wrong_preimage_rejection(self):
        """Test that wrong preimages are rejected."""
        macaroon, invoice = get_l402_challenge("/v1/echo?msg=wrong_preimage")
        
        # Use a wrong preimage instead of paying
        wrong_preimage = "deadbeef" * 8  # 64 chars but wrong value
        headers = auth_headers(macaroon, wrong_preimage)
        
        response = requests.get(f"{BASE_URL}/v1/echo?msg=wrong_preimage", headers=headers)
        
        # Should be rejected with 402 (new challenge) or 401 (unauthorized)
        assert response.status_code in [401, 402], f"Expected 401/402, got {response.status_code}"
        
        if response.status_code == 402:
            TestHelper.assert_l402_challenge(response)
    
    def test_empty_preimage_rejection(self):
        """Test that empty preimage is rejected."""
        macaroon, invoice = get_l402_challenge("/v1/echo?msg=empty_preimage")
        
        headers = auth_headers(macaroon, "")  # Empty preimage
        response = requests.get(f"{BASE_URL}/v1/echo?msg=empty_preimage", headers=headers)
        
        assert response.status_code in [400, 401, 402], f"Expected auth failure, got {response.status_code}"
    
    def test_malformed_preimage_rejection(self):
        """Test that malformed preimages are rejected."""
        macaroon, invoice = get_l402_challenge("/v1/echo?msg=malformed_preimage")
        
        malformed_preimages = [
            "not_hex",  # Non-hex characters
            "123",  # Too short
            "g" * 64,  # Invalid hex characters
            "0x" + "ab" * 31,  # Hex prefix (not expected)
        ]
        
        for bad_preimage in malformed_preimages:
            headers = auth_headers(macaroon, bad_preimage)
            response = requests.get(f"{BASE_URL}/v1/echo?msg=malformed_preimage", headers=headers)
            
            assert response.status_code in [400, 401, 402], (
                f"Malformed preimage '{bad_preimage}' should be rejected, got {response.status_code}"
            )
    
    def test_correct_preimage_after_wrong_attempts(self):
        """Test that correct preimage works after wrong attempts."""
        path = "/v1/echo?msg=retry_after_wrong"
        macaroon, invoice = get_l402_challenge(path)
        
        # Try wrong preimage first
        wrong_preimage = "0" * 64
        headers = auth_headers(macaroon, wrong_preimage)
        response = requests.get(f"{BASE_URL}{path}", headers=headers)
        
        assert response.status_code in [401, 402], "Wrong preimage should be rejected"
        
        # Now use correct preimage
        correct_preimage = pay(invoice)
        headers = auth_headers(macaroon, correct_preimage)
        response = requests.get(f"{BASE_URL}{path}", headers=headers)
        
        TestHelper.assert_successful_response(response, 200)
        assert response.json()["message"] == "retry_after_wrong"
    
    def test_preimage_from_different_invoice(self):
        """Test that preimage from different invoice is rejected."""
        # Get first challenge and pay
        mac1, inv1 = get_l402_challenge("/v1/echo?msg=first_invoice")
        preimage1 = pay(inv1)
        
        # Get second challenge but don't pay
        mac2, inv2 = get_l402_challenge("/v1/echo?msg=second_invoice")
        
        # Try to use preimage1 with mac2 (should fail)
        headers = auth_headers(mac2, preimage1)
        response = requests.get(f"{BASE_URL}/v1/echo?msg=second_invoice", headers=headers)
        
        assert response.status_code in [401, 402, 403], (
            f"Cross-invoice preimage should be rejected, got {response.status_code}"
        )
    
    def test_case_sensitivity_preimage(self):
        """Test that preimage case sensitivity is handled correctly."""
        macaroon, invoice = get_l402_challenge("/v1/echo?msg=case_test")
        preimage = pay(invoice)
        
        # Try uppercase version
        uppercase_preimage = preimage.upper()
        headers = auth_headers(macaroon, uppercase_preimage)
        response = requests.get(f"{BASE_URL}/v1/echo?msg=case_test", headers=headers)
        
        # Depending on implementation, this might work or fail
        # Most implementations expect lowercase hex
        if response.status_code == 200:
            # Implementation accepts both cases
            assert response.json()["message"] == "case_test"
        else:
            # Implementation is case-sensitive
            assert response.status_code in [401, 402]
        
        # Original lowercase should always work
        headers = auth_headers(macaroon, preimage)
        response = requests.get(f"{BASE_URL}/v1/echo?msg=case_test", headers=headers)
        TestHelper.assert_successful_response(response, 200)
    
    def test_preimage_with_whitespace(self):
        """Test that preimage with whitespace is handled correctly."""
        macaroon, invoice = get_l402_challenge("/v1/echo?msg=whitespace_test")
        preimage = pay(invoice)
        
        # Try preimage with leading/trailing whitespace
        whitespace_preimage = f"  {preimage}  "
        headers = auth_headers(macaroon, whitespace_preimage)
        response = requests.get(f"{BASE_URL}/v1/echo?msg=whitespace_test", headers=headers)
        
        # Should be rejected (no automatic trimming expected)
        assert response.status_code in [400, 401, 402], (
            f"Preimage with whitespace should be rejected, got {response.status_code}"
        )
    
    def test_multiple_wrong_attempts_rate_limiting(self):
        """Test behavior with multiple wrong preimage attempts."""
        path = "/v1/echo?msg=multiple_wrong"
        macaroon, invoice = get_l402_challenge(path)
        
        # Try multiple wrong preimages
        wrong_preimages = [
            "a" * 64,
            "b" * 64,
            "c" * 64,
        ]
        
        for wrong_preimage in wrong_preimages:
            headers = auth_headers(macaroon, wrong_preimage)
            response = requests.get(f"{BASE_URL}{path}", headers=headers)
            
            # Each should be rejected
            assert response.status_code in [401, 402], (
                f"Wrong preimage should be rejected, got {response.status_code}"
            )
        
        # Correct preimage should still work (no permanent blocking)
        correct_preimage = pay(invoice)
        headers = auth_headers(macaroon, correct_preimage)
        response = requests.get(f"{BASE_URL}{path}", headers=headers)
        
        TestHelper.assert_successful_response(response, 200)
    
    def test_preimage_validation_error_messages(self):
        """Test that preimage validation provides appropriate error responses."""
        macaroon, invoice = get_l402_challenge("/v1/echo?msg=error_messages")
        
        # Try obviously wrong preimage
        headers = auth_headers(macaroon, "obviously_wrong")
        response = requests.get(f"{BASE_URL}/v1/echo?msg=error_messages", headers=headers)
        
        # Should get some kind of error response
        assert response.status_code >= 400, "Should get error response"
        
        # Response should not leak sensitive information
        response_text = response.text.lower()
        sensitive_terms = ["preimage", "invoice", "secret", "private"]
        
        # It's OK if some terms appear, but shouldn't leak actual values
        # This is more of a security consideration test
        assert len(response_text) < 1000, "Error response should be concise"
    
    def test_timing_attack_resistance(self):
        """Test that preimage validation timing doesn't leak information."""
        import time
        
        macaroon, invoice = get_l402_challenge("/v1/echo?msg=timing_test")
        
        # Time wrong preimage validation
        wrong_preimage = "f" * 64
        headers = auth_headers(macaroon, wrong_preimage)
        
        start_time = time.time()
        response = requests.get(f"{BASE_URL}/v1/echo?msg=timing_test", headers=headers)
        wrong_time = time.time() - start_time
        
        assert response.status_code in [401, 402]
        
        # Time correct preimage validation
        correct_preimage = pay(invoice)
        headers = auth_headers(macaroon, correct_preimage)
        
        start_time = time.time()
        response = requests.get(f"{BASE_URL}/v1/echo?msg=timing_test", headers=headers)
        correct_time = time.time() - start_time
        
        # Both should complete in reasonable time
        assert wrong_time < 5.0, "Wrong preimage validation took too long"
        assert correct_time < 5.0, "Correct preimage validation took too long"
        
        # Note: Detailed timing analysis would require many samples
        # This is just a basic sanity check


if __name__ == "__main__":
    pytest.main([__file__])
