"""
Receipts Worker - Listens to Lightning invoice settlements and stores receipts
"""
import asyncio
import json
import os
import sys
from datetime import datetime
from typing import Optional

import asyncpg
import grpc
from grpc import aio as aio_grpc

# Add the generated gRPC files to the path (we'll generate these)
sys.path.append(os.path.join(os.path.dirname(__file__), 'grpc_generated'))

# Configuration
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/l402_api")
LND_HOST = os.getenv("LND_HOST", "localhost:10009")
LND_MACAROON_PATH = os.getenv("LND_MACAROON_PATH", "/lnd/admin.macaroon")
LND_TLS_PATH = os.getenv("LND_TLS_PATH", "/lnd/tls.cert")

class ReceiptsWorker:
    def __init__(self):
        self.db_pool = None
        self.lnd_stub = None
        self.running = False
    
    async def setup_database(self):
        """Initialize database connection"""
        try:
            self.db_pool = await asyncpg.create_pool(DATABASE_URL)
            print("Database connection established")
        except Exception as e:
            print(f"Failed to connect to database: {e}")
            raise
    
    def setup_lnd_connection(self):
        """Setup LND gRPC connection"""
        try:
            # Read TLS cert
            with open(LND_TLS_PATH, 'rb') as f:
                tls_cert = f.read()
            
            # Read macaroon
            with open(LND_MACAROON_PATH, 'rb') as f:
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
            channel = aio_grpc.secure_channel(LND_HOST, combined_credentials)
            
            # Import LND gRPC stubs (these would be generated from .proto files)
            # For now, we'll use a mock implementation
            print("LND gRPC connection setup (mock mode)")
            print(f"   Host: {LND_HOST}")
            print(f"   TLS: {LND_TLS_PATH}")
            print(f"   Macaroon: {LND_MACAROON_PATH}")
            
            return channel
            
        except Exception as e:
            print(f"Failed to setup LND connection: {e}")
            # For development, continue without LND connection
            return None
    
    async def store_receipt(self, invoice_hash: str, preimage: str, amount_msat: int, 
                          route: str = "", memo: str = ""):
        """Store a payment receipt in the database"""
        if not self.db_pool:
            print("Database not connected")
            return
        
        try:
            async with self.db_pool.acquire() as conn:
                await conn.execute(
                    """
                    INSERT INTO receipts (invoice_hash, preimage, amount_msat, route, memo)
                    VALUES ($1, $2, $3, $4, $5)
                    ON CONFLICT (invoice_hash) DO NOTHING
                    """,
                    invoice_hash, preimage, amount_msat, route, memo
                )
                
                print(f"Receipt stored: {invoice_hash[:16]}... ({amount_msat} msat)")
                
        except Exception as e:
            print(f"Failed to store receipt: {e}")
    
    async def listen_for_settlements(self):
        """Listen for Lightning invoice settlements (mock implementation)"""
        print("Starting invoice settlement listener...")
        
        # Mock settlement events for development
        # In a real implementation, this would subscribe to LND's invoice stream
        settlement_count = 0
        
        while self.running:
            try:
                # Simulate periodic settlements for testing
                await asyncio.sleep(30)  # Check every 30 seconds
                
                # Mock settlement data
                settlement_count += 1
                mock_settlement = {
                    "invoice_hash": f"mock_hash_{settlement_count:04d}",
                    "preimage": f"mock_preimage_{settlement_count:04d}",
                    "amount_msat": 3000 + (settlement_count % 3) * 1000,  # Vary amounts
                    "route": f"/v1/echo" if settlement_count % 2 == 0 else "/v1/summarize",
                    "memo": f"L402 payment #{settlement_count}"
                }
                
                await self.store_receipt(**mock_settlement)
                
                # Also log metrics for observability
                await self.log_metrics(settlement_count, mock_settlement["amount_msat"])
                
            except asyncio.CancelledError:
                print("Settlement listener cancelled")
                break
            except Exception as e:
                print(f"Error in settlement listener: {e}")
                await asyncio.sleep(5)  # Wait before retrying
    
    async def log_metrics(self, count: int, amount_msat: int):
        """Log metrics for observability"""
        try:
            async with self.db_pool.acquire() as conn:
                # Update simple metrics table
                await conn.execute(
                    """
                    INSERT INTO metrics (metric_name, metric_value, timestamp)
                    VALUES ('receipts_processed', $1, NOW())
                    """,
                    count
                )
                
                await conn.execute(
                    """
                    INSERT INTO metrics (metric_name, metric_value, timestamp)
                    VALUES ('total_revenue_msat', $1, NOW())
                    """,
                    amount_msat
                )
        except Exception as e:
            # Don't fail the main process for metrics errors
            print(f"Metrics logging failed: {e}")
    
    async def start(self):
        """Start the receipts worker"""
        print("Starting Receipts Worker...")
        
        # Setup database
        await self.setup_database()
        
        # Setup LND connection
        lnd_channel = self.setup_lnd_connection()
        
        # Start listening
        self.running = True
        
        try:
            await self.listen_for_settlements()
        except KeyboardInterrupt:
            print("Received interrupt signal")
        finally:
            await self.cleanup()
    
    async def cleanup(self):
        """Clean up resources"""
        print("Cleaning up...")
        self.running = False
        
        if self.db_pool:
            await self.db_pool.close()
            print("Database connection closed")

async def main():
    """Main entry point"""
    worker = ReceiptsWorker()
    
    try:
        await worker.start()
    except Exception as e:
        print(f"Worker failed: {e}")
        sys.exit(1)

if __name__ == "__main__":
    print("=" * 50)
    print("L402 Receipts Worker")
    print("=" * 50)
    
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nWorker stopped by user")
    except Exception as e:
        print(f"\nWorker crashed: {e}")
        sys.exit(1)
