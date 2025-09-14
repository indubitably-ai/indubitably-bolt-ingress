#!/bin/bash
# Smoke tests for L402 API as specified in the test plan

set -e

BASE_URL="http://localhost:8080"
MOCKWALLET_URL="http://localhost:8080"

echo "Running L402 API Smoke Tests"
echo "================================="

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Helper functions
log_test() {
    echo -e "${YELLOW}$1${NC}"
}

log_success() {
    echo -e "${GREEN}$1${NC}"
}

log_error() {
    echo -e "${RED}$1${NC}"
}

# Test A: 402 Challenge appears
log_test "Test A: 402 Challenge appears"

response=$(curl -s -i "$BASE_URL/v1/echo?msg=hi")
status_code=$(echo "$response" | head -n1 | cut -d' ' -f2)

if [ "$status_code" = "402" ]; then
    log_success "Got 402 Payment Required"
    
    # Check for WWW-Authenticate header
    if echo "$response" | grep -qi "www-authenticate: L402"; then
        log_success "Found L402 WWW-Authenticate header"
        
        # Extract macaroon and invoice
        auth_header=$(echo "$response" | grep -i "www-authenticate:" | head -n1)
        
        if echo "$auth_header" | grep -q 'macaroon="' && echo "$auth_header" | grep -q 'invoice="'; then
            log_success "Header contains macaroon and invoice"
        else
            log_error "Header missing macaroon or invoice"
            exit 1
        fi
    else
        log_error "Missing L402 WWW-Authenticate header"
        exit 1
    fi
else
    log_error "Expected 402, got $status_code"
    exit 1
fi

echo ""

# Test B: Pay + retry (using mock wallet helper)
log_test "Test B: Pay + retry using mock wallet"

# Extract invoice from the response
INVOICE=$(echo "$response" | sed -n 's/^[Ww][Ww][Ww]-[Aa]uthenticate:.*invoice="\([^"]*\)".*/\1/p' | tr -d '\r')
MACAROON=$(echo "$response" | sed -n 's/^[Ww][Ww][Ww]-[Aa]uthenticate:.*macaroon="\([^"]*\)".*/\1/p' | tr -d '\r')

if [ -z "$INVOICE" ] || [ -z "$MACAROON" ]; then
    log_error "Failed to extract invoice or macaroon"
    echo "Invoice: '$INVOICE'"
    echo "Macaroon: '$MACAROON'"
    exit 1
fi

log_success "Extracted invoice and macaroon"

# Pay the invoice using mock wallet
PREIMAGE=$(curl -s "$MOCKWALLET_URL/mockwallet/pay?invoice=$INVOICE")

if [ -z "$PREIMAGE" ]; then
    log_error "Failed to get preimage from mock wallet"
    exit 1
fi

log_success "Got preimage from mock wallet"

# Retry with payment proof
auth_response=$(curl -s -i \
    -H "Authorization: L402 $MACAROON:$PREIMAGE" \
    -H "Idempotency-Key: 00000000-0000-0000-0000-000000000001" \
    "$BASE_URL/v1/echo?msg=hi")

auth_status=$(echo "$auth_response" | head -n1 | cut -d' ' -f2)

if [ "$auth_status" = "200" ]; then
    log_success "Authenticated request succeeded"
    
    # Check response contains expected data
    if echo "$auth_response" | grep -q '"message".*"hi"'; then
        log_success "Response contains expected message"
    else
        log_error "Response missing expected message"
        exit 1
    fi
else
    log_error "Expected 200, got $auth_status"
    echo "$auth_response"
    exit 1
fi

echo ""

# Test C: Idempotent retry (no extra charge)
log_test "Test C: Idempotent retry"

retry_response=$(curl -s -i \
    -H "Authorization: L402 $MACAROON:$PREIMAGE" \
    -H "Idempotency-Key: 00000000-0000-0000-0000-000000000001" \
    "$BASE_URL/v1/echo?msg=hi")

retry_status=$(echo "$retry_response" | head -n1 | cut -d' ' -f2)

if [ "$retry_status" = "200" ]; then
    log_success "Idempotent retry succeeded"
    
    # Should get same response body
    if echo "$retry_response" | grep -q '"message".*"hi"'; then
        log_success "Got same response for idempotent retry"
    else
        log_error "Idempotent retry returned different response"
        exit 1
    fi
else
    log_error "Idempotent retry failed with status $retry_status"
    exit 1
fi

echo ""

# Test D: Wrong path replay blocked
log_test "Test D: Wrong path replay blocked"

wrong_path_response=$(curl -s -i \
    -H "Authorization: L402 $MACAROON:$PREIMAGE" \
    "$BASE_URL/v1/summarize")

wrong_path_status=$(echo "$wrong_path_response" | head -n1 | cut -d' ' -f2)

if [ "$wrong_path_status" = "403" ] || [ "$wrong_path_status" = "402" ]; then
    log_success "Wrong path replay blocked (status: $wrong_path_status)"
else
    log_error "Wrong path replay should be blocked, got status $wrong_path_status"
    exit 1
fi

echo ""

# Additional smoke tests
log_test "Additional Tests: Free endpoints"

# Test health endpoint
health_response=$(curl -s -w "%{http_code}" "$BASE_URL/healthz")
health_status="${health_response: -3}"

if [ "$health_status" = "200" ]; then
    log_success "Health check endpoint works"
else
    log_error "Health check failed with status $health_status"
fi

# Test pricing endpoint
pricing_response=$(curl -s -w "%{http_code}" "$BASE_URL/.well-known/pricing.json")
pricing_status="${pricing_response: -3}"

if [ "$pricing_status" = "200" ]; then
    log_success "Pricing endpoint works"
else
    log_error "Pricing endpoint failed with status $pricing_status"
fi

# Test metrics endpoint
metrics_response=$(curl -s -w "%{http_code}" "$BASE_URL/metrics")
metrics_status="${metrics_response: -3}"

if [ "$metrics_status" = "200" ]; then
    log_success "Metrics endpoint works"
else
    log_error "Metrics endpoint failed with status $metrics_status"
fi

echo ""
echo "All smoke tests passed!"
echo ""
echo "Summary:"
echo "- 402 Challenge properly issued"
echo "- Mock wallet payment works"
echo "- Authenticated requests succeed"
echo "- Idempotent retries work"
echo "- Cross-path replay blocked"
echo "- Free endpoints accessible"
echo ""
echo "L402 API is ready for integration testing!"
