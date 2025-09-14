#!/bin/bash

# L402 API Development Setup Script

set -e

echo "Setting up L402 API development environment..."

# Check if Docker is running
if ! docker info > /dev/null 2>&1; then
    echo "Docker is not running. Please start Docker and try again."
    exit 1
fi

# Check if Docker Compose is available
if ! command -v docker-compose > /dev/null 2>&1; then
    echo "docker-compose not found. Please install Docker Compose."
    exit 1
fi

# Create necessary directories
echo "Creating directories..."
mkdir -p ../api/grpc_generated
mkdir -p ../sdk-js/src
mkdir -p ../sdk-py/src
mkdir -p ../ops/grafana
mkdir -p ../ops/prometheus

# Generate self-signed certificates for development
echo "Generating development certificates..."
if command -v mkcert > /dev/null 2>&1; then
    echo "Using mkcert for trusted certificates..."
    mkcert -install
    mkcert localhost 127.0.0.1 ::1
    mkdir -p certs
    mv localhost+2.pem certs/server.crt
    mv localhost+2-key.pem certs/server.key
else
    echo "Using openssl for self-signed certificates..."
    mkdir -p certs
    openssl req -x509 -newkey rsa:4096 -keyout certs/server.key -out certs/server.crt \
        -days 365 -nodes -subj "/CN=localhost"
fi

# Start the development environment
echo "Starting Docker containers..."
docker-compose up -d --build

# Wait for services to be ready
echo "Waiting for services to start..."
sleep 10

# Check service health
echo "Checking service health..."

# Check database
if docker-compose exec -T db pg_isready -U postgres > /dev/null 2>&1; then
    echo "Database is ready"
else
    echo "Database not ready yet"
fi

# Check API
if curl -f http://localhost:8000/healthz > /dev/null 2>&1; then
    echo "API is ready"
else
    echo "API not ready yet"
fi

# Check Redis
if docker-compose exec -T redis redis-cli ping > /dev/null 2>&1; then
    echo "Redis is ready"
else
    echo "Redis not ready yet"
fi

echo ""
echo "Development environment setup complete!"
echo ""
echo "Services available at:"
echo "  API:           http://localhost:8000"
echo "  API Docs:      http://localhost:8000/docs"
echo "  Database:      localhost:5432"
echo "  Redis:         localhost:6379"
echo "  Aperture:      http://localhost:8082 (proxy)"
echo "  LiTd UI:       https://localhost:8443"
echo "  Grafana:       http://localhost:3000 (when configured)"
echo ""
echo "Test the API:"
echo "  curl http://localhost:8000/healthz"
echo "  curl http://localhost:8000/.well-known/pricing.json"
echo "  curl http://localhost:8082/v1/echo?msg=hello  # Should return 402"
echo ""
echo "View logs:"
echo "  docker-compose logs -f api"
echo "  docker-compose logs -f aperture"
echo ""
echo "Stop environment:"
echo "  docker-compose down"
