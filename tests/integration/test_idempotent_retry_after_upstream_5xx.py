"""
Integration test for idempotent retry after upstream 5xx errors
"""
import pytest
import requests
from tests.conftest import BASE_URL, get_l402_challenge, pay, auth_headers, TestHelper


class TestIdempotentRetryAfter5xx:
    """Test idempotent behavior when upstream returns 5xx errors."""
    
    def test_idempotent_retry_after_upstream_5xx(self):
        """Test that idempotent retry works after upstream 5xx without extra payment."""
        # Use a special message that might trigger 5xx in the API
        # (This would need to be implemented in the API for testing)
        path = "/v1/echo?msg=force500"
        idempotency_key = "test-5xx-retry-12345"
        
        # Get payment
        macaroon, invoice = get_l402_challenge(path)
        preimage = pay(invoice)
        
        headers = auth_headers(macaroon, preimage, idempotency_key)
        
        # First call - might return 5xx if API has special handling for "force500"
        response1 = requests.get(f"{BASE_URL}{path}", headers=headers)
        
        # If the API doesn't have special 5xx handling, this test will pass differently
        if response1.status_code >= 500:
            # API returned 5xx as expected
            
            # Retry with same idempotency key - should work without extra payment
            response2 = requests.get(f"{BASE_URL}{path}", headers=headers)
            
            # Second attempt should either:
            # 1. Succeed (if the upstream issue is resolved)
            # 2. Return the same 5xx (if issue persists)
            # 3. Return cached response if idempotency store cached the 5xx
            
            # The key point is that we shouldn't get a 402 (no extra payment required)
            assert response2.status_code != 402, "Should not require new payment on retry"
            
        else:
            # API doesn't have special 5xx handling, so we got 200
            # Verify normal idempotent behavior
            TestHelper.assert_successful_response(response1, 200)
            
            # Retry should return same response
            response2 = requests.get(f"{BASE_URL}{path}", headers=headers)
            TestHelper.assert_successful_response(response2, 200)
            
            # Should be identical responses
            assert response1.json() == response2.json()
    
    def test_different_idempotency_keys_independent(self):
        """Test that different idempotency keys are handled independently."""
        path = "/v1/echo?msg=independent_keys"
        
        # Get payment
        macaroon, invoice = get_l402_challenge(path)
        preimage = pay(invoice)
        
        # Make requests with different idempotency keys
        key1 = "independent-test-key-1"
        key2 = "independent-test-key-2"
        
        headers1 = auth_headers(macaroon, preimage, key1)
        headers2 = auth_headers(macaroon, preimage, key2)
        
        # Both should work independently
        response1 = requests.get(f"{BASE_URL}{path}", headers=headers1)
        response2 = requests.get(f"{BASE_URL}{path}", headers=headers2)
        
        TestHelper.assert_successful_response(response1, 200)
        TestHelper.assert_successful_response(response2, 200)
        
        # Should have different request hashes or timestamps
        data1 = response1.json()
        data2 = response2.json()
        
        # Both should have the same message but potentially different timestamps
        assert data1["message"] == data2["message"]
    
    def test_idempotency_without_key(self):
        """Test behavior when no idempotency key is provided."""
        path = "/v1/echo?msg=no_idempotency_key"
        
        # Get payment
        macaroon, invoice = get_l402_challenge(path)
        preimage = pay(invoice)
        
        # Make request without idempotency key
        headers = {"Authorization": f"L402 {macaroon}:{preimage}"}
        
        response1 = requests.get(f"{BASE_URL}{path}", headers=headers)
        TestHelper.assert_successful_response(response1, 200)
        
        # Second request should also work (no idempotency enforcement)
        response2 = requests.get(f"{BASE_URL}{path}", headers=headers)
        TestHelper.assert_successful_response(response2, 200)
        
        # Responses might be different (different timestamps)
        data1 = response1.json()
        data2 = response2.json()
        
        assert data1["message"] == data2["message"]
    
    def test_idempotency_key_format_validation(self):
        """Test that idempotency key format is validated appropriately."""
        path = "/v1/echo?msg=key_format_test"
        
        # Get payment
        macaroon, invoice = get_l402_challenge(path)
        preimage = pay(invoice)
        
        # Test various idempotency key formats
        valid_keys = [
            "simple-key",
            "12345678-1234-1234-1234-123456789012",  # UUID format
            "key_with_underscores",
            "KeyWithMixedCase",
            "key-123-with-numbers",
        ]
        
        for key in valid_keys:
            headers = auth_headers(macaroon, preimage, key)
            response = requests.get(f"{BASE_URL}{path}", headers=headers)
            
            # Should work with valid key formats
            TestHelper.assert_successful_response(response, 200)
    
    def test_idempotency_key_length_limits(self):
        """Test idempotency key length handling."""
        path = "/v1/echo?msg=key_length_test"
        
        # Get payment
        macaroon, invoice = get_l402_challenge(path)
        preimage = pay(invoice)
        
        # Test very short key
        short_key = "a"
        headers = auth_headers(macaroon, preimage, short_key)
        response = requests.get(f"{BASE_URL}{path}", headers=headers)
        TestHelper.assert_successful_response(response, 200)
        
        # Test very long key
        long_key = "x" * 1000
        headers = auth_headers(macaroon, preimage, long_key)
        response = requests.get(f"{BASE_URL}{path}", headers=headers)
        
        # Should either work or return appropriate error (not 402)
        assert response.status_code != 402, "Long key shouldn't require new payment"
        
        if response.status_code != 200:
            # If rejected, should be 400 (bad request) not auth error
            assert response.status_code == 400
    
    def test_idempotency_across_different_requests(self):
        """Test that idempotency keys are scoped to specific requests."""
        key = "cross-request-test-key"
        
        # Get payments for different requests
        mac1, inv1 = get_l402_challenge("/v1/echo?msg=first")
        preimage1 = pay(inv1)
        
        mac2, inv2 = get_l402_challenge("/v1/echo?msg=second")
        preimage2 = pay(inv2)
        
        # Use same idempotency key for both (should be allowed)
        headers1 = auth_headers(mac1, preimage1, key)
        headers2 = auth_headers(mac2, preimage2, key)
        
        response1 = requests.get(f"{BASE_URL}/v1/echo?msg=first", headers=headers1)
        response2 = requests.get(f"{BASE_URL}/v1/echo?msg=second", headers=headers2)
        
        TestHelper.assert_successful_response(response1, 200)
        TestHelper.assert_successful_response(response2, 200)
        
        # Should have different messages
        assert response1.json()["message"] == "first"
        assert response2.json()["message"] == "second"
    
    def test_idempotency_with_request_body_changes(self):
        """Test idempotency behavior with POST requests and body changes."""
        # Test with summarize endpoint that accepts POST
        idempotency_key = "post-idempotency-test"
        
        # First request with specific body
        body1 = {"text": "First text to summarize", "max_length": 50}
        # Get payment for summarize endpoint (bind to POST + body)
        macaroon, invoice = get_l402_challenge("/v1/summarize", method="POST", json=body1)
        preimage = pay(invoice)
        headers = auth_headers(macaroon, preimage, idempotency_key)
        
        response1 = requests.post(f"{BASE_URL}/v1/summarize", json=body1, headers=headers)
        TestHelper.assert_successful_response(response1, 200)
        
        # Retry with same idempotency key and same body
        response2 = requests.post(f"{BASE_URL}/v1/summarize", json=body1, headers=headers)
        TestHelper.assert_successful_response(response2, 200)
        
        # Should get same response (idempotent)
        assert response1.json() == response2.json()
        
        # Try with different body but same idempotency key
        body2 = {"text": "Different text to summarize", "max_length": 50}
        response3 = requests.post(f"{BASE_URL}/v1/summarize", json=body2, headers=headers)
        
        # This should either:
        # 1. Return the cached response from first request (strict idempotency)
        # 2. Require new payment (402) due to request hash mismatch
        # 3. Return error due to conflicting idempotency key usage
        
        if response3.status_code == 200:
            # Returned cached response
            assert response3.json() == response1.json()
        elif response3.status_code == 402:
            # Requires new payment due to different request
            TestHelper.assert_l402_challenge(response3)
        else:
            # Some other error handling
            assert response3.status_code >= 400
    
    def test_concurrent_idempotent_requests(self):
        """Test concurrent requests with same idempotency key."""
        import threading
        import time
        
        path = "/v1/echo?msg=concurrent_idempotent"
        idempotency_key = "concurrent-test-key"
        
        # Get payment
        macaroon, invoice = get_l402_challenge(path)
        preimage = pay(invoice)
        
        headers = auth_headers(macaroon, preimage, idempotency_key)
        
        results = []
        errors = []
        
        def make_request():
            try:
                response = requests.get(f"{BASE_URL}{path}", headers=headers)
                results.append(response)
            except Exception as e:
                errors.append(str(e))
        
        # Start multiple concurrent requests
        threads = []
        for _ in range(3):
            thread = threading.Thread(target=make_request)
            threads.append(thread)
            thread.start()
        
        # Wait for all to complete
        for thread in threads:
            thread.join(timeout=10)
        
        # All should succeed
        assert len(errors) == 0, f"Errors occurred: {errors}"
        assert len(results) == 3, f"Expected 3 results, got {len(results)}"
        
        # All should return 200
        for response in results:
            TestHelper.assert_successful_response(response, 200)
        
        # All should return the same data (idempotent)
        first_data = results[0].json()
        for response in results[1:]:
            assert response.json() == first_data


if __name__ == "__main__":
    pytest.main([__file__])
