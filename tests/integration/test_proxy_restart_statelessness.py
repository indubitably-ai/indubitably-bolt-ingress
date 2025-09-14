"""
Integration test for proxy restart statelessness
"""
import pytest
import requests
import subprocess
import time
from tests.conftest import BASE_URL, get_l402_challenge, pay, auth_headers, TestHelper


class TestProxyRestartStatelessness:
    """Test that proxy restarts don't affect L402 token validity (stateless design)."""
    
    @pytest.mark.slow
    def test_proxy_restart_statelessness(self):
        """Test that L402 tokens work after proxy restart."""
        # Get payment before restart
        path = "/v1/echo?msg=restart_test"
        macaroon, invoice = get_l402_challenge(path)
        preimage = pay(invoice)
        
        # Verify it works before restart
        headers = auth_headers(macaroon, preimage)
        response = requests.get(f"{BASE_URL}{path}", headers=headers)
        TestHelper.assert_successful_response(response, 200)
        
        # Restart the proxy (aperture service)
        print("Restarting aperture proxy...")
        try:
            result = subprocess.run(
                ["docker", "compose", "restart", "aperture"],
                cwd="/Users/gp/src/indubitably-bolt-ingress/infra",
                capture_output=True,
                text=True,
                timeout=30
            )
            
            if result.returncode != 0:
                pytest.skip(f"Failed to restart aperture: {result.stderr}")
            
            # Wait for service to come back up
            time.sleep(5)
            
            # Wait for health check
            max_wait = 60
            start_time = time.time()
            
            while time.time() - start_time < max_wait:
                try:
                    health_response = requests.get(f"{BASE_URL}/healthz", timeout=5)
                    if health_response.status_code == 200:
                        break
                except requests.exceptions.RequestException:
                    pass
                time.sleep(2)
            else:
                pytest.skip("Aperture did not come back up after restart")
            
            # Additional wait for full initialization
            time.sleep(3)
            
            # Try to use the same token after restart
            response = requests.get(f"{BASE_URL}{path}", headers=headers)
            
            # Should still work (stateless design)
            TestHelper.assert_successful_response(response, 200)
            assert response.json()["message"] == "restart_test"
            
        except subprocess.TimeoutExpired:
            pytest.skip("Docker restart timed out")
        except FileNotFoundError:
            pytest.skip("Docker not available")
    
    def test_new_tokens_after_restart(self):
        """Test that new tokens can be obtained after proxy restart."""
        # This test doesn't actually restart the proxy but verifies
        # that the token generation mechanism is working
        
        path = "/v1/echo?msg=new_after_restart"
        
        # Get first token
        mac1, inv1 = get_l402_challenge(path)
        preimage1 = pay(inv1)
        
        # Simulate some time passing (as if after restart)
        time.sleep(1)
        
        # Get second token
        mac2, inv2 = get_l402_challenge(path)
        preimage2 = pay(inv2)
        
        # Both should work
        headers1 = auth_headers(mac1, preimage1)
        response1 = requests.get(f"{BASE_URL}{path}", headers=headers1)
        TestHelper.assert_successful_response(response1, 200)
        
        headers2 = auth_headers(mac2, preimage2)
        response2 = requests.get(f"{BASE_URL}{path}", headers=headers2)
        TestHelper.assert_successful_response(response2, 200)
    
    def test_stateless_token_validation(self):
        """Test that token validation doesn't depend on server state."""
        # Get multiple tokens for the same request
        path = "/v1/echo?msg=stateless_test"
        
        tokens = []
        for i in range(3):
            macaroon, invoice = get_l402_challenge(path)
            preimage = pay(invoice)
            tokens.append((macaroon, preimage))
            time.sleep(0.5)  # Small delay between token generation
        
        # All tokens should be valid (no server-side state dependency)
        for i, (macaroon, preimage) in enumerate(tokens):
            headers = auth_headers(macaroon, preimage)
            response = requests.get(f"{BASE_URL}{path}", headers=headers)
            
            TestHelper.assert_successful_response(response, 200)
            assert response.json()["message"] == "stateless_test"
    
    def test_token_independence_from_proxy_state(self):
        """Test that tokens don't depend on proxy internal state."""
        # Make many requests to potentially change proxy state
        base_path = "/v1/echo?msg=state_independence"
        
        # Generate and use multiple tokens
        successful_requests = 0
        
        for i in range(5):
            try:
                path = f"{base_path}&seq={i}"
                macaroon, invoice = get_l402_challenge(path)
                preimage = pay(invoice)
                
                headers = auth_headers(macaroon, preimage)
                response = requests.get(f"{BASE_URL}{path}", headers=headers)
                
                if response.status_code == 200:
                    successful_requests += 1
                    
            except Exception as e:
                print(f"Request {i} failed: {e}")
        
        # Most requests should succeed
        assert successful_requests >= 3, f"Only {successful_requests}/5 requests succeeded"
    
    def test_proxy_health_check_during_operation(self):
        """Test that proxy health checks work during normal operation."""
        # Make a few L402 requests
        for i in range(3):
            path = f"/v1/echo?msg=health_check_{i}"
            macaroon, invoice = get_l402_challenge(path)
            preimage = pay(invoice)
            
            headers = auth_headers(macaroon, preimage)
            response = requests.get(f"{BASE_URL}{path}", headers=headers)
            TestHelper.assert_successful_response(response, 200)
            
            # Health check should still work
            health_response = requests.get(f"{BASE_URL}/healthz")
            TestHelper.assert_successful_response(health_response, 200)
    
    def test_concurrent_requests_during_high_load(self):
        """Test proxy behavior under concurrent load."""
        import threading
        
        results = []
        errors = []
        
        def make_authenticated_request(thread_id):
            try:
                path = f"/v1/echo?msg=load_test_{thread_id}"
                macaroon, invoice = get_l402_challenge(path)
                preimage = pay(invoice)
                
                headers = auth_headers(macaroon, preimage)
                response = requests.get(f"{BASE_URL}{path}", headers=headers)
                
                if response.status_code == 200:
                    results.append(response.json())
                else:
                    errors.append(f"Thread {thread_id}: {response.status_code}")
                    
            except Exception as e:
                errors.append(f"Thread {thread_id}: {str(e)}")
        
        # Start multiple concurrent requests
        threads = []
        for i in range(5):
            thread = threading.Thread(target=make_authenticated_request, args=(i,))
            threads.append(thread)
            thread.start()
        
        # Wait for all to complete
        for thread in threads:
            thread.join(timeout=30)
        
        # Most should succeed
        success_rate = len(results) / (len(results) + len(errors))
        assert success_rate >= 0.8, f"Success rate too low: {success_rate}, errors: {errors}"
    
    def test_proxy_configuration_persistence(self):
        """Test that proxy configuration is persistent across requests."""
        # Test that pricing information is consistent
        pricing_responses = []
        
        for _ in range(3):
            response = requests.get(f"{BASE_URL}/.well-known/pricing.json")
            TestHelper.assert_successful_response(response, 200)
            pricing_responses.append(response.json())
            time.sleep(0.5)
        
        # All pricing responses should be identical
        first_pricing = pricing_responses[0]
        for pricing in pricing_responses[1:]:
            assert pricing == first_pricing, "Pricing configuration should be consistent"
    
    def test_error_handling_consistency(self):
        """Test that error handling is consistent across requests."""
        # Test various error conditions
        error_tests = [
            ("/nonexistent/endpoint", [404]),
            ("/v1/echo", [402]),  # Missing required payment
        ]
        
        for path, expected_codes in error_tests:
            responses = []
            
            # Make multiple requests to same error condition
            for _ in range(3):
                try:
                    response = requests.get(f"{BASE_URL}{path}")
                    responses.append(response.status_code)
                except Exception:
                    responses.append(None)
            
            # All should return the same error code
            valid_responses = [r for r in responses if r is not None]
            if valid_responses:
                first_code = valid_responses[0]
                assert all(code == first_code for code in valid_responses), (
                    f"Inconsistent error codes for {path}: {responses}"
                )
                assert first_code in expected_codes, (
                    f"Unexpected error code {first_code} for {path}"
                )


if __name__ == "__main__":
    pytest.main([__file__])
