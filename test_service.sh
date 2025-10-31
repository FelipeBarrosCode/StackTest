#!/bin/bash

# Test script for the Python execution service

echo "Testing Python Execution Service..."

# Test 1: Health check
echo "1. Testing health endpoint..."
curl -s http://localhost:8080/health | jq '.' || echo "Health check failed"

echo -e "\n2. Testing script execution..."
# Test 2: Execute the test script
curl -X POST -F "file=@test_script.py" http://localhost:8080/execute | jq '.' || echo "Script execution failed"

echo -e "\n3. Testing API documentation..."
# Test 3: Get API info
curl -s http://localhost:8080/ | jq '.' || echo "API info failed"

echo -e "\nTesting complete!"
