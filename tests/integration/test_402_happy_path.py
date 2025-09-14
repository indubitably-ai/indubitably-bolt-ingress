"""
Integration test for L402 happy path flow
"""
import pytest
import requests
from tests.conftest import BASE_URL, get_l402_challenge, pay, auth_headers, TestHelper, compute_canonical_request_hash


class TestL402HappyPath:
    """Test the complete L402 payment flow."""
    
    def test_happy_path_echo(self):
        """Test successful L402 flow for echo endpoint."""
        # Step 1: Request protected endpoint, expect 402
        response = requests.get(f"{BASE_URL}/v1/echo?msg=hello")
        TestHelper.assert_l402_challenge(response)
        
        # Step 2: Extract macaroon and invoice from challenge
        macaroon, invoice = get_l402_challenge("/v1/echo?msg=hello")
        
        assert macaroon is not None
        assert invoice is not None
        assert invoice.startswith("lnbc") or len(invoice) > 10  # Basic invoice validation
        
        # Step 3: Pay the invoice
        preimage = pay(invoice)
        assert preimage is not None
        assert len(preimage) == 64  # SHA256 hex length
        
        # Step 4: Retry request with payment proof
        headers = auth_headers(macaroon, preimage)
        response = requests.get(f"{BASE_URL}/v1/echo?msg=hello", headers=headers)
        
        TestHelper.assert_successful_response(response, 200)
        
        # Step 5: Verify response content
        data = response.json()
        assert "message" in data
        assert data["message"] == "hello"
        assert "timestamp" in data
        assert "request_hash" in data
    
    def test_happy_path_summarize(self):
        """Test successful L402 flow for summarize endpoint."""
        # Step 1: Request protected endpoint, expect 402
        response = requests.post(f"{BASE_URL}/v1/summarize")
        TestHelper.assert_l402_challenge(response)
        
        # Step 2: Get challenge for POST request with body
        request_body = {"text": "This is a test text for summarization", "max_length": 50}
        response = requests.post(f"{BASE_URL}/v1/summarize", json=request_body)
        TestHelper.assert_l402_challenge(response)
        
        # Extract challenge (bound to POST and body)
        macaroon, invoice = get_l402_challenge("/v1/summarize", method="POST", json=request_body)
        
        # Step 3: Pay the invoice
        preimage = pay(invoice)
        
        # Step 4: Retry with payment proof
        headers = auth_headers(macaroon, preimage)
        response = requests.post(
            f"{BASE_URL}/v1/summarize", 
            json=request_body, 
            headers=headers
        )
        
        TestHelper.assert_successful_response(response, 200)
        
        # Step 5: Verify response content
        data = response.json()
        assert "summary" in data
        assert "original_length" in data
        assert "summary_length" in data
        assert "request_hash" in data
    
    def test_free_endpoints_no_payment(self):
        """Test that free endpoints don't require payment."""
        # Health check should be free
        response = requests.get(f"{BASE_URL}/healthz")
        TestHelper.assert_successful_response(response, 200)
        
        data = response.json()
        assert "status" in data
        assert data["status"] == "healthy"
        
        # Pricing info should be free
        response = requests.get(f"{BASE_URL}/.well-known/pricing.json")
        TestHelper.assert_successful_response(response, 200)
        
        data = response.json()
        assert "version" in data
        assert "routes" in data
        assert len(data["routes"]) > 0
    
    def test_request_hash_consistency(self):
        """Test that request hash is consistent across the flow."""
        path = "/v1/echo?msg=consistency_test"
        
        # Get initial 402 response
        response = requests.get(f"{BASE_URL}{path}")
        TestHelper.assert_l402_challenge(response)
        
        initial_hash = TestHelper.extract_request_hash(response)
        # If proxy doesn't include X-Request-Hash on 402, compute expected from request
        if initial_hash is None:
            initial_hash = compute_canonical_request_hash("GET", path)
        
        # Complete payment flow
        macaroon, invoice = get_l402_challenge(path)
        preimage = pay(invoice)
        
        # Make authenticated request
        headers = auth_headers(macaroon, preimage)
        response = requests.get(f"{BASE_URL}{path}", headers=headers)
        
        TestHelper.assert_successful_response(response, 200)
        
        # Verify request hash is consistent
        final_hash = TestHelper.extract_request_hash(response)
        assert final_hash == initial_hash
        
        # Also check in response body
        data = response.json()
        assert data["request_hash"] == initial_hash
    
    def test_different_messages_different_payments(self):
        """Test that different messages require different payments."""
        # First request
        macaroon1, invoice1 = get_l402_challenge("/v1/echo?msg=first")
        preimage1 = pay(invoice1)
        
        # Second request with different message
        macaroon2, invoice2 = get_l402_challenge("/v1/echo?msg=second")
        preimage2 = pay(invoice2)
        
        # Should have different invoices and preimages
        assert invoice1 != invoice2
        assert preimage1 != preimage2
        assert macaroon1 != macaroon2
        
        # Both should work for their respective requests
        headers1 = auth_headers(macaroon1, preimage1)
        response1 = requests.get(f"{BASE_URL}/v1/echo?msg=first", headers=headers1)
        TestHelper.assert_successful_response(response1, 200)
        assert response1.json()["message"] == "first"
        
        headers2 = auth_headers(macaroon2, preimage2)
        response2 = requests.get(f"{BASE_URL}/v1/echo?msg=second", headers=headers2)
        TestHelper.assert_successful_response(response2, 200)
        assert response2.json()["message"] == "second"
    
    def test_payment_timing(self):
        """Test that the payment flow completes in reasonable time."""
        import time
        
        start_time = time.time()
        
        # Complete full payment flow
        macaroon, invoice = get_l402_challenge("/v1/echo?msg=timing_test")
        preimage = pay(invoice)
        
        headers = auth_headers(macaroon, preimage)
        response = requests.get(f"{BASE_URL}/v1/echo?msg=timing_test", headers=headers)
        
        end_time = time.time()
        
        TestHelper.assert_successful_response(response, 200)
        
        # Should complete within reasonable time (adjust as needed)
        total_time = end_time - start_time
        assert total_time < 5.0, f"Payment flow took too long: {total_time}s"
    
    def test_concurrent_payments(self):
        """Test that concurrent payments work correctly."""
        import threading
        import time
        
        results = []
        errors = []
        
        def make_payment(msg_suffix):
            try:
                path = f"/v1/echo?msg=concurrent_{msg_suffix}"
                macaroon, invoice = get_l402_challenge(path)
                preimage = pay(invoice)
                
                headers = auth_headers(macaroon, preimage)
                response = requests.get(f"{BASE_URL}{path}", headers=headers)
                
                if response.status_code == 200:
                    results.append(response.json())
                else:
                    errors.append(f"Request {msg_suffix} failed: {response.status_code}")
            except Exception as e:
                errors.append(f"Request {msg_suffix} error: {str(e)}")
        
        # Start multiple concurrent requests
        threads = []
        for i in range(3):
            thread = threading.Thread(target=make_payment, args=(i,))
            threads.append(thread)
            thread.start()
        
        # Wait for all to complete
        for thread in threads:
            thread.join(timeout=10)
        
        # Verify results
        assert len(errors) == 0, f"Errors occurred: {errors}"
        assert len(results) == 3, f"Expected 3 results, got {len(results)}"
        
        # Each should have different messages
        messages = [r["message"] for r in results]
        assert len(set(messages)) == 3, "Messages should be unique"


if __name__ == "__main__":
    pytest.main([__file__])
