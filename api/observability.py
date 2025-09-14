"""
Observability and metrics for L402 API
"""
import time
import json
import asyncio
from typing import Dict, Any, Optional
from datetime import datetime, timedelta
from dataclasses import dataclass, asdict
from collections import defaultdict, deque


@dataclass
class MetricPoint:
    """A single metric data point."""
    name: str
    value: float
    timestamp: float
    labels: Dict[str, str] = None
    
    def __post_init__(self):
        if self.labels is None:
            self.labels = {}


class MetricsCollector:
    """Collects and stores metrics for L402 operations."""
    
    def __init__(self, max_points: int = 10000):
        """Initialize metrics collector with maximum data points to keep."""
        self.max_points = max_points
        self.metrics: Dict[str, deque] = defaultdict(lambda: deque(maxlen=max_points))
        self.counters: Dict[str, float] = defaultdict(float)
        self.gauges: Dict[str, float] = defaultdict(float)
        self._lock = asyncio.Lock()
    
    async def increment_counter(self, name: str, value: float = 1.0, labels: Dict[str, str] = None):
        """Increment a counter metric."""
        async with self._lock:
            key = self._make_key(name, labels)
            self.counters[key] += value
            
            point = MetricPoint(
                name=name,
                value=self.counters[key],
                timestamp=time.time(),
                labels=labels or {}
            )
            self.metrics[name].append(point)
    
    async def set_gauge(self, name: str, value: float, labels: Dict[str, str] = None):
        """Set a gauge metric value."""
        async with self._lock:
            key = self._make_key(name, labels)
            self.gauges[key] = value
            
            point = MetricPoint(
                name=name,
                value=value,
                timestamp=time.time(),
                labels=labels or {}
            )
            self.metrics[name].append(point)
    
    async def record_histogram(self, name: str, value: float, labels: Dict[str, str] = None):
        """Record a histogram value (stored as individual points)."""
        async with self._lock:
            point = MetricPoint(
                name=name,
                value=value,
                timestamp=time.time(),
                labels=labels or {}
            )
            self.metrics[name].append(point)
    
    def _make_key(self, name: str, labels: Dict[str, str] = None) -> str:
        """Create a unique key for metric with labels."""
        if not labels:
            return name
        
        label_str = ",".join(f"{k}={v}" for k, v in sorted(labels.items()))
        return f"{name}{{{label_str}}}"
    
    async def get_metrics(self, name: str = None, since: float = None) -> Dict[str, Any]:
        """Get metrics data, optionally filtered by name and time."""
        async with self._lock:
            result = {}
            
            metrics_to_include = [name] if name else self.metrics.keys()
            
            for metric_name in metrics_to_include:
                if metric_name not in self.metrics:
                    continue
                
                points = list(self.metrics[metric_name])
                
                if since:
                    points = [p for p in points if p.timestamp >= since]
                
                result[metric_name] = [asdict(p) for p in points]
            
            return result
    
    async def get_summary(self) -> Dict[str, Any]:
        """Get a summary of all metrics."""
        async with self._lock:
            summary = {
                "counters": dict(self.counters),
                "gauges": dict(self.gauges),
                "metrics_count": {name: len(points) for name, points in self.metrics.items()},
                "timestamp": time.time()
            }
            
            return summary


class L402Metrics:
    """L402-specific metrics tracking."""
    
    def __init__(self, collector: MetricsCollector):
        self.collector = collector
    
    async def record_402_issued(self, path: str, price_msat: int):
        """Record that a 402 challenge was issued."""
        await self.collector.increment_counter(
            "l402_402_issued_total",
            labels={"path": path}
        )
        
        await self.collector.record_histogram(
            "l402_price_msat",
            price_msat,
            labels={"path": path}
        )
    
    async def record_payment_accepted(self, path: str, price_msat: int, response_time_ms: float):
        """Record that a payment was accepted and request completed."""
        await self.collector.increment_counter(
            "l402_accept_total",
            labels={"path": path, "status": "success"}
        )
        
        await self.collector.record_histogram(
            "l402_response_time_ms",
            response_time_ms,
            labels={"path": path}
        )
        
        await self.collector.increment_counter(
            "l402_revenue_msat_total",
            value=price_msat,
            labels={"path": path}
        )
    
    async def record_payment_rejected(self, path: str, reason: str):
        """Record that a payment was rejected."""
        await self.collector.increment_counter(
            "l402_reject_total",
            labels={"path": path, "reason": reason}
        )
    
    async def record_request_error(self, path: str, error_code: int):
        """Record request errors."""
        await self.collector.increment_counter(
            "l402_error_total",
            labels={"path": path, "code": str(error_code)}
        )
    
    async def record_idempotency_hit(self, path: str):
        """Record idempotency cache hit."""
        await self.collector.increment_counter(
            "l402_idempotency_hit_total",
            labels={"path": path}
        )
    
    async def set_active_connections(self, count: int):
        """Set the number of active connections."""
        await self.collector.set_gauge("l402_active_connections", count)
    
    async def set_pending_invoices(self, count: int):
        """Set the number of pending invoices."""
        await self.collector.set_gauge("l402_pending_invoices", count)


class RequestLogger:
    """Structured request logging for L402 operations."""
    
    def __init__(self):
        self.request_logs: deque = deque(maxlen=1000)  # Keep last 1000 requests
    
    def log_request(
        self,
        request_id: str,
        method: str,
        path: str,
        request_hash: str,
        status_code: int,
        response_time_ms: float,
        price_msat: Optional[int] = None,
        payment_hash: Optional[str] = None,
        error: Optional[str] = None
    ):
        """Log a request with structured data."""
        log_entry = {
            "timestamp": datetime.utcnow().isoformat(),
            "request_id": request_id,
            "method": method,
            "path": path,
            "request_hash": request_hash,
            "status_code": status_code,
            "response_time_ms": response_time_ms,
            "price_msat": price_msat,
            "payment_hash": payment_hash[:16] + "..." if payment_hash else None,
            "error": error
        }
        
        self.request_logs.append(log_entry)
        
        # Print structured log (in production, send to logging system)
        print(json.dumps(log_entry, separators=(',', ':')))
    
    def get_recent_logs(self, limit: int = 100) -> list:
        """Get recent log entries."""
        return list(self.request_logs)[-limit:]


class HealthChecker:
    """Health check functionality for L402 services."""
    
    def __init__(self, metrics_collector: MetricsCollector):
        self.metrics = metrics_collector
        self.health_checks = {}
        self.last_check_time = {}
    
    async def register_check(self, name: str, check_func, interval_seconds: int = 30):
        """Register a health check function."""
        self.health_checks[name] = {
            "func": check_func,
            "interval": interval_seconds,
            "last_result": None,
            "last_error": None
        }
    
    async def run_checks(self) -> Dict[str, Any]:
        """Run all health checks and return results."""
        results = {}
        current_time = time.time()
        
        for name, check_config in self.health_checks.items():
            last_check = self.last_check_time.get(name, 0)
            
            if current_time - last_check >= check_config["interval"]:
                try:
                    result = await check_config["func"]()
                    check_config["last_result"] = result
                    check_config["last_error"] = None
                    self.last_check_time[name] = current_time
                    
                    # Record health check metric
                    await self.metrics.set_gauge(
                        f"health_check_{name}",
                        1.0 if result else 0.0
                    )
                    
                except Exception as e:
                    check_config["last_result"] = False
                    check_config["last_error"] = str(e)
                    
                    await self.metrics.set_gauge(f"health_check_{name}", 0.0)
            
            results[name] = {
                "healthy": check_config["last_result"],
                "error": check_config["last_error"],
                "last_check": self.last_check_time.get(name)
            }
        
        return results
    
    async def is_healthy(self) -> bool:
        """Check if all health checks are passing."""
        results = await self.run_checks()
        return all(check["healthy"] for check in results.values())


# Global instances (would be properly injected in production)
metrics_collector = MetricsCollector()
l402_metrics = L402Metrics(metrics_collector)
request_logger = RequestLogger()
health_checker = HealthChecker(metrics_collector)


async def setup_default_health_checks():
    """Set up default health checks."""
    
    async def check_database():
        """Check database connectivity."""
        # This would check actual database connection
        return True
    
    async def check_lightning_node():
        """Check Lightning node connectivity."""
        # This would check actual LND connection
        return True
    
    async def check_memory_usage():
        """Check memory usage."""
        import psutil
        memory_percent = psutil.virtual_memory().percent
        return memory_percent < 90  # Healthy if < 90% memory usage
    
    await health_checker.register_check("database", check_database, 30)
    await health_checker.register_check("lightning_node", check_lightning_node, 60)
    await health_checker.register_check("memory", check_memory_usage, 15)


def format_metrics_for_prometheus() -> str:
    """Format metrics in Prometheus exposition format."""
    # This would format metrics for Prometheus scraping
    # For now, return a simple format
    lines = [
        "# HELP l402_402_issued_total Total number of 402 challenges issued",
        "# TYPE l402_402_issued_total counter",
        "l402_402_issued_total 0",
        "",
        "# HELP l402_accept_total Total number of accepted payments",
        "# TYPE l402_accept_total counter", 
        "l402_accept_total 0",
        "",
        "# HELP l402_revenue_msat_total Total revenue in millisatoshis",
        "# TYPE l402_revenue_msat_total counter",
        "l402_revenue_msat_total 0"
    ]
    
    return "\n".join(lines)
