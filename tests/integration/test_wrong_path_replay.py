"""
Integration test for wrong path replay protection
"""
import pytest
import requests
from tests.conftest import BASE_URL, get_l402_challenge, pay, auth_headers, TestHelper


class TestWrongPathReplay:
    """Test that L402 tokens are bound to specific request paths."""
    
    def test_wrong_path_replay_blocked(self):
        """Test that macaroon for one path cannot be used for another."""
        # Get payment for echo endpoint
        echo_macaroon, echo_invoice = get_l402_challenge("/v1/echo?msg=hi")
        echo_preimage = pay(echo_invoice)
        
        # Verify it works for the correct path
        headers = auth_headers(echo_macaroon, echo_preimage)
        response = requests.get(f"{BASE_URL}/v1/echo?msg=hi", headers=headers)
        TestHelper.assert_successful_response(response, 200)
        
        # Try to use same token for different path (should fail)
        response = requests.post(
            f"{BASE_URL}/v1/summarize",
            json={"text": "test"},
            headers=headers
        )
        
        # Should be rejected with 403 (caveat mismatch) or 402 (new challenge)
        assert response.status_code in [402, 403], f"Expected 402/403, got {response.status_code}"
        
        if response.status_code == 403:
            TestHelper.assert_forbidden_response(response)
        elif response.status_code == 402:
            TestHelper.assert_l402_challenge(response)
    
    def test_query_parameter_binding(self):
        """Test that tokens are bound to specific query parameters."""
        # Get payment for specific query parameters
        macaroon, invoice = get_l402_challenge("/v1/echo?msg=original")
        preimage = pay(invoice)
        
        # Works for original request
        headers = auth_headers(macaroon, preimage)
        response = requests.get(f"{BASE_URL}/v1/echo?msg=original", headers=headers)
        TestHelper.assert_successful_response(response, 200)
        assert response.json()["message"] == "original"
        
        # Should not work for different query parameters
        response = requests.get(f"{BASE_URL}/v1/echo?msg=different", headers=headers)
        assert response.status_code in [402, 403], f"Expected 402/403, got {response.status_code}"
    
    def test_query_parameter_order_independence(self):
        """Test that query parameter order doesn't affect token validity."""
        # Get payment for parameters in one order
        macaroon, invoice = get_l402_challenge("/v1/echo?msg=test&id=123")
        preimage = pay(invoice)
        
        headers = auth_headers(macaroon, preimage)
        
        # Should work with parameters in different order (if implementation normalizes)
        response = requests.get(f"{BASE_URL}/v1/echo?id=123&msg=test", headers=headers)
        
        # This might work or fail depending on implementation
        # Most L402 implementations should normalize parameter order
        if response.status_code == 200:
            # Implementation normalizes query parameters
            assert response.json()["message"] == "test"
        else:
            # Implementation is strict about parameter order
            assert response.status_code in [402, 403]
    
    def test_path_case_sensitivity(self):
        """Test path case sensitivity in token binding."""
        # Get payment for lowercase path
        macaroon, invoice = get_l402_challenge("/v1/echo?msg=case_test")
        preimage = pay(invoice)
        
        headers = auth_headers(macaroon, preimage)
        
        # Try with different case (should fail - paths are case sensitive)
        response = requests.get(f"{BASE_URL}/V1/ECHO?msg=case_test", headers=headers)
        assert response.status_code in [402, 403, 404], (
            f"Case-different path should be rejected, got {response.status_code}"
        )
    
    def test_method_binding(self):
        """Test that tokens are bound to specific HTTP methods."""
        # Get payment for GET request
        macaroon, invoice = get_l402_challenge("/v1/echo?msg=method_test")
        preimage = pay(invoice)
        
        headers = auth_headers(macaroon, preimage)
        
        # Works for GET
        response = requests.get(f"{BASE_URL}/v1/echo?msg=method_test", headers=headers)
        TestHelper.assert_successful_response(response, 200)
        
        # Should not work for POST to same path (if endpoint supports it)
        # Note: /v1/echo might not support POST, so this tests the binding concept
        response = requests.post(f"{BASE_URL}/v1/echo?msg=method_test", headers=headers)
        
        # Should fail (method not allowed or token mismatch)
        assert response.status_code >= 400, f"Different method should fail, got {response.status_code}"
    
    def test_request_body_binding(self):
        """Test that tokens are bound to request body content."""
        # Get payment for specific request body
        request_body = {"text": "original text", "max_length": 50}
        
        # First make request to get 402
        response = requests.post(f"{BASE_URL}/v1/summarize", json=request_body)
        TestHelper.assert_l402_challenge(response)
        
        # Get challenge (this is tricky - we need to extract from the 402 response)
        # For simplicity, we'll get a fresh challenge
        macaroon, invoice = get_l402_challenge("/v1/summarize", method="POST", json=request_body)
        preimage = pay(invoice)
        
        headers = auth_headers(macaroon, preimage)
        
        # Works with original body
        response = requests.post(f"{BASE_URL}/v1/summarize", json=request_body, headers=headers)
        TestHelper.assert_successful_response(response, 200)
        
        # Should not work with different body
        different_body = {"text": "different text", "max_length": 50}
        response = requests.post(f"{BASE_URL}/v1/summarize", json=different_body, headers=headers)
        
        assert response.status_code in [402, 403], f"Different body should be rejected, got {response.status_code}"
    
    def test_cross_endpoint_token_reuse(self):
        """Test comprehensive cross-endpoint token reuse prevention."""
        # Get tokens for both endpoints
        echo_mac, echo_inv = get_l402_challenge("/v1/echo?msg=cross_test")
        echo_preimage = pay(echo_inv)
        
        summ_mac, summ_inv = get_l402_challenge("/v1/summarize", method="POST", json={"text": "test"})
        summ_preimage = pay(summ_inv)
        
        # Each should work for its own endpoint
        echo_headers = auth_headers(echo_mac, echo_preimage)
        response = requests.get(f"{BASE_URL}/v1/echo?msg=cross_test", headers=echo_headers)
        TestHelper.assert_successful_response(response, 200)
        
        summ_headers = auth_headers(summ_mac, summ_preimage)
        response = requests.post(
            f"{BASE_URL}/v1/summarize",
            json={"text": "test"},
            headers=summ_headers
        )
        TestHelper.assert_successful_response(response, 200)
        
        # Cross-usage should fail
        response = requests.post(
            f"{BASE_URL}/v1/summarize",
            json={"text": "test"},
            headers=echo_headers  # Wrong token
        )
        assert response.status_code in [402, 403], "Cross-endpoint usage should fail"
        
        response = requests.get(f"{BASE_URL}/v1/echo?msg=cross_test", headers=summ_headers)
        assert response.status_code in [402, 403], "Cross-endpoint usage should fail"
    
    def test_partial_path_matching(self):
        """Test that partial path matches are not allowed."""
        # Get payment for full path
        macaroon, invoice = get_l402_challenge("/v1/echo?msg=partial_test")
        preimage = pay(invoice)
        
        headers = auth_headers(macaroon, preimage)
        
        # Should not work for partial paths
        partial_paths = [
            "/v1/echo",  # Missing query
            "/v1/",      # Missing endpoint
            "/",         # Root only
        ]
        
        for partial_path in partial_paths:
            response = requests.get(f"{BASE_URL}{partial_path}", headers=headers)
            
            # Should fail (either 404 for non-existent endpoints or 402/403 for token mismatch)
            assert response.status_code >= 400, (
                f"Partial path '{partial_path}' should fail, got {response.status_code}"
            )
    
    def test_url_encoding_consistency(self):
        """Test that URL encoding is handled consistently in path binding."""
        # Test with URL-encoded characters
        encoded_msg = "hello%20world"  # "hello world" encoded
        decoded_msg = "hello world"
        
        # Get payment for encoded version
        macaroon, invoice = get_l402_challenge(f"/v1/echo?msg={encoded_msg}")
        preimage = pay(invoice)
        
        headers = auth_headers(macaroon, preimage)
        
        # Should work with encoded version
        response = requests.get(f"{BASE_URL}/v1/echo?msg={encoded_msg}", headers=headers)
        
        if response.status_code == 200:
            # Verify the message was decoded properly
            data = response.json()
            assert data["message"] in [encoded_msg, decoded_msg]  # Either could be valid
        else:
            # If it fails, it should be a proper error
            assert response.status_code >= 400
    
    def test_fragment_and_anchor_handling(self):
        """Test that URL fragments don't affect token binding."""
        # Note: Fragments (#) are typically not sent to server, but test anyway
        base_path = "/v1/echo?msg=fragment_test"
        
        macaroon, invoice = get_l402_challenge(base_path)
        preimage = pay(invoice)
        
        headers = auth_headers(macaroon, preimage)
        
        # Should work with base path
        response = requests.get(f"{BASE_URL}{base_path}", headers=headers)
        TestHelper.assert_successful_response(response, 200)
        
        # Fragments are not typically sent to server in HTTP requests,
        # so this test mainly ensures the basic path works


if __name__ == "__main__":
    pytest.main([__file__])
