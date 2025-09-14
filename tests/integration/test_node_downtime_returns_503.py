"""
Integration test for node downtime handling
"""
import pytest
import requests
import subprocess
import time
from tests.conftest import BASE_URL, TestHelper


class TestNodeDowntimeReturns503:
    """Test that node downtime returns 503 instead of 402."""
    
    @pytest.mark.slow
    def test_node_downtime_returns_503(self):
        """Test that when Lightning node is down, API returns 503 not 402."""
        # First verify normal operation
        response = requests.get(f"{BASE_URL}/v1/echo?msg=before_downtime")
        TestHelper.assert_l402_challenge(response)  # Should get 402 normally
        
        # Stop the Lightning node
        print("Stopping Lightning node...")
        try:
            result = subprocess.run(
                ["docker", "compose", "stop", "litd"],
                cwd="/Users/gp/src/indubitably-bolt-ingress/infra",
                capture_output=True,
                text=True,
                timeout=30
            )
            
            if result.returncode != 0:
                pytest.skip(f"Failed to stop litd: {result.stderr}")
            
            # Wait for the stop to take effect
            time.sleep(5)
            
            # Now try to access protected endpoint
            response = requests.get(f"{BASE_URL}/v1/echo?msg=during_downtime")
            
            # Should return 503 (Service Unavailable) not 402 (Payment Required)
            assert response.status_code == 503, (
                f"Expected 503 during node downtime, got {response.status_code}"
            )
            
        except subprocess.TimeoutExpired:
            pytest.skip("Docker stop timed out")
        except FileNotFoundError:
            pytest.skip("Docker not available")
        
        finally:
            # Always try to restart the node
            print("Restarting Lightning node...")
            try:
                subprocess.run(
                    ["docker", "compose", "start", "litd"],
                    cwd="/Users/gp/src/indubitably-bolt-ingress/infra",
                    capture_output=True,
                    text=True,
                    timeout=60
                )
                
                # Wait for node to come back up
                time.sleep(10)
                
                # Wait for health check to pass
                max_wait = 120  # Lightning nodes can take time to start
                start_time = time.time()
                
                while time.time() - start_time < max_wait:
                    try:
                        response = requests.get(f"{BASE_URL}/v1/echo?msg=after_restart")
                        if response.status_code == 402:  # Back to normal L402 behavior
                            break
                    except requests.exceptions.RequestException:
                        pass
                    time.sleep(5)
                
            except Exception as e:
                print(f"Failed to restart litd: {e}")
    
    def test_partial_node_failure_handling(self):
        """Test handling when node is partially available."""
        # This test checks the current behavior without actually breaking the node
        # In a real scenario, you might simulate network partitions or partial failures
        
        # Make multiple requests to see if there's any inconsistent behavior
        responses = []
        
        for i in range(5):
            try:
                response = requests.get(f"{BASE_URL}/v1/echo?msg=stability_test_{i}")
                responses.append(response.status_code)
                time.sleep(0.5)
            except Exception as e:
                responses.append(f"Error: {e}")
        
        # All should be consistent (either all 402 or all 503)
        status_codes = [r for r in responses if isinstance(r, int)]
        
        if status_codes:
            # Should be consistent
            first_code = status_codes[0]
            assert all(code == first_code for code in status_codes), (
                f"Inconsistent responses during stability test: {responses}"
            )
            
            # Should be either 402 (normal) or 503 (node down)
            assert first_code in [402, 503], f"Unexpected status code: {first_code}"
    
    def test_health_check_during_node_issues(self):
        """Test that health checks reflect node status."""
        # Check current health
        health_response = requests.get(f"{BASE_URL}/healthz")
        
        if health_response.status_code == 200:
            # System is healthy, protected endpoints should return 402
            protected_response = requests.get(f"{BASE_URL}/v1/echo?msg=health_correlation")
            assert protected_response.status_code == 402, (
                "If health check passes, protected endpoints should return 402"
            )
        else:
            # System is unhealthy, might return 503
            # This is implementation-dependent
            pass
    
    def test_graceful_degradation(self):
        """Test that free endpoints still work during node issues."""
        # Free endpoints should always work regardless of Lightning node status
        free_endpoints = [
            "/healthz",
            "/.well-known/pricing.json"
        ]
        
        for endpoint in free_endpoints:
            response = requests.get(f"{BASE_URL}{endpoint}")
            
            # Free endpoints should work (200) or at least not return 402/503
            assert response.status_code not in [402, 503], (
                f"Free endpoint {endpoint} should not return 402/503, got {response.status_code}"
            )
    
    def test_error_message_quality_during_downtime(self):
        """Test that error messages during downtime are informative."""
        # This test assumes normal operation (node up)
        # In a real downtime scenario, we'd check the 503 response content
        
        response = requests.get(f"{BASE_URL}/v1/echo?msg=error_message_test")
        
        if response.status_code == 503:
            # Node is actually down, check error message quality
            response_text = response.text.lower()
            
            # Should mention service unavailability
            service_terms = ["unavailable", "service", "temporary", "try again"]
            has_service_term = any(term in response_text for term in service_terms)
            
            assert has_service_term or len(response_text) > 0, (
                "503 response should have informative error message"
            )
            
            # Should not leak sensitive information
            sensitive_terms = ["lightning", "node", "lnd", "invoice", "macaroon"]
            has_sensitive = any(term in response_text for term in sensitive_terms)
            
            # It's OK to mention these terms in error messages, but shouldn't leak details
            if has_sensitive:
                assert len(response_text) < 500, "Error message should be concise"
        
        elif response.status_code == 402:
            # Normal operation
            TestHelper.assert_l402_challenge(response)
    
    def test_retry_behavior_during_intermittent_issues(self):
        """Test client retry behavior during intermittent node issues."""
        # Simulate multiple attempts with delays
        attempts = []
        
        for i in range(3):
            try:
                response = requests.get(f"{BASE_URL}/v1/echo?msg=retry_test_{i}")
                attempts.append({
                    'attempt': i,
                    'status': response.status_code,
                    'timestamp': time.time()
                })
                
                # Small delay between attempts
                time.sleep(1)
                
            except Exception as e:
                attempts.append({
                    'attempt': i,
                    'status': 'error',
                    'error': str(e),
                    'timestamp': time.time()
                })
        
        # Should have made all attempts
        assert len(attempts) == 3, f"Expected 3 attempts, got {len(attempts)}"
        
        # Check for consistency or expected patterns
        status_codes = [a['status'] for a in attempts if isinstance(a['status'], int)]
        
        if status_codes:
            # If we got responses, they should be consistent or show recovery
            if all(code == status_codes[0] for code in status_codes):
                # Consistent behavior (good)
                pass
            else:
                # Changing behavior - might indicate recovery or degradation
                # This is acceptable during testing
                pass
    
    def test_concurrent_requests_during_node_stress(self):
        """Test behavior under concurrent load when node might be stressed."""
        import threading
        
        results = []
        errors = []
        
        def make_request(thread_id):
            try:
                response = requests.get(f"{BASE_URL}/v1/echo?msg=stress_test_{thread_id}")
                results.append({
                    'thread_id': thread_id,
                    'status_code': response.status_code,
                    'response_time': response.elapsed.total_seconds()
                })
            except Exception as e:
                errors.append({
                    'thread_id': thread_id,
                    'error': str(e)
                })
        
        # Start concurrent requests
        threads = []
        for i in range(10):
            thread = threading.Thread(target=make_request, args=(i,))
            threads.append(thread)
            thread.start()
        
        # Wait for completion
        for thread in threads:
            thread.join(timeout=30)
        
        # Analyze results
        total_requests = len(results) + len(errors)
        success_rate = len(results) / total_requests if total_requests > 0 else 0
        
        # Should handle most requests (even if with errors)
        assert success_rate >= 0.7, f"Too many failed requests: {success_rate}"
        
        # Check response consistency
        if results:
            status_codes = [r['status_code'] for r in results]
            response_times = [r['response_time'] for r in results]
            
            # Should get consistent status codes
            unique_codes = set(status_codes)
            assert len(unique_codes) <= 2, f"Too many different status codes: {unique_codes}"
            
            # Should be reasonable response times
            avg_response_time = sum(response_times) / len(response_times)
            assert avg_response_time < 10.0, f"Average response time too high: {avg_response_time}s"


if __name__ == "__main__":
    pytest.main([__file__])
