#!/usr/bin/env python3
"""
Basic L402 API Client Example
"""

import asyncio
import json
from l402_client import IndubitablyBoltIngress, MockWallet, LNbitsWallet


async def basic_example():
    """Basic usage with mock wallet"""
    print("Basic L402 Client Example")
    print("=" * 40)
    
    # Create mock wallet for testing
    wallet = MockWallet(auto_pay=True)
    
    # Create client
    async with IndubitablyBoltIngress("http://localhost:8082", wallet) as client:
        print("Making requests to L402 API...")
        
        # Test free endpoint
        print("\n1. Testing free endpoint (/healthz)")
        try:
            response = await client.get("/healthz")
            print(f"   Status: {response.status_code}")
            print(f"   Response: {response.json()}")
        except Exception as e:
            print(f"   Error: {e}")
        
        # Test paid endpoint
        print("\n2. Testing paid endpoint (/v1/echo)")
        try:
            response = await client.get("/v1/echo?msg=Hello%20L402!")
            print(f"   Status: {response.status_code}")
            print(f"   Response: {response.json()}")
            print(f"   Request Hash: {response.headers.get('X-Request-Hash', 'N/A')}")
        except Exception as e:
            print(f"   Error: {e}")
        
        # Test POST endpoint
        print("\n3. Testing POST endpoint (/v1/summarize)")
        try:
            response = await client.post("/v1/summarize", json={
                "text": "This is a long text that needs to be summarized. It contains multiple sentences and should be shortened to demonstrate the summarization API endpoint.",
                "max_length": 50
            })
            print(f"   Status: {response.status_code}")
            print(f"   Response: {response.json()}")
        except Exception as e:
            print(f"   Error: {e}")


async def callback_example():
    """Example with event callbacks"""
    print("\nCallback Example")
    print("=" * 40)
    
    def on_invoice(invoice: str, amount_msat: int):
        print(f"Invoice received: {invoice[:30]}... ({amount_msat} msat)")
    
    def on_payment_start(invoice: str):
        print(f"Starting payment for: {invoice[:30]}...")
    
    def on_payment_success(payment_result):
        print(f"Payment successful!")
        print(f"   Preimage: {payment_result.preimage}")
        print(f"   Amount: {payment_result.amount_msat} msat")
    
    def on_retry(url: str):
        print(f"Retrying request to: {url}")
    
    wallet = MockWallet(auto_pay=True)
    
    async with IndubitablyBoltIngress(
        "http://localhost:8082",
        wallet,
        max_fee_msat=10000,  # 10 sats max
        on_invoice=on_invoice,
        on_payment_start=on_payment_start,
        on_payment_success=on_payment_success,
        on_retry=on_retry
    ) as client:
        response = await client.get("/v1/echo?msg=Callback%20Test")
        print(f"Final response: {response.status_code}")


async def idempotency_example():
    """Example demonstrating idempotency"""
    print("\nIdempotency Example")
    print("=" * 40)
    
    wallet = MockWallet(auto_pay=True)
    
    async with IndubitablyBoltIngress("http://localhost:8082", wallet) as client:
        # Use the same idempotency key for multiple requests
        headers = {"Idempotency-Key": "test-key-123"}
        
        print("Making first request...")
        response1 = await client.get("/v1/echo?msg=Idempotent", headers=headers)
        print(f"Response 1: {response1.status_code}")
        
        print("Making second request with same idempotency key...")
        response2 = await client.get("/v1/echo?msg=Idempotent", headers=headers)
        print(f"Response 2: {response2.status_code}")
        
        # Should get the same response without additional payment
        print(f"Same response: {response1.json() == response2.json()}")


async def lnbits_example():
    """Example with LNbits wallet (requires real LNbits instance)"""
    print("\nLNbits Wallet Example")
    print("=" * 40)
    
    # Uncomment and configure for real LNbits testing
    # wallet = LNbitsWallet(
    #     base_url="https://legend.lnbits.com",
    #     api_key="your_lnbits_invoice_key_here"
    # )
    
    # async with IndubitablyBoltIngress("http://localhost:8082", wallet) as client:
    #     response = await client.get("/v1/echo?msg=LNbits%20Test")
    #     print(f"Response: {response.json()}")
    
    print("LNbits example requires configuration - see source code")


async def main():
    """Run all examples"""
    try:
        await basic_example()
        await callback_example()
        await idempotency_example()
        await lnbits_example()
        
        print("\nAll examples completed!")
        
    except KeyboardInterrupt:
        print("\nExamples interrupted by user")
    except Exception as e:
        print(f"\nExample failed: {e}")


if __name__ == "__main__":
    print("L402 API Client Examples")
    print("Make sure the L402 API is running on http://localhost:8082")
    print("Start with: cd infra && ./dev-setup.sh")
    print()
    
    asyncio.run(main())
