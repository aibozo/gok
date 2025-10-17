#!/bin/bash
# Test Brave integration through the API
# Temporarily disable Tavily by unsetting the env var

echo "🔍 Testing Brave search through the API (Tavily disabled)..."
echo ""

# Unset Tavily to force Brave
unset TAVILY_API_KEY

# Restart the API server with Brave only
echo "Restarting API server with Brave provider..."
pkill -f "uvicorn.*app.main:app" 2>/dev/null
sleep 2

# Start server in background
cd /home/kil/dev/agentic-kg-starter
source apps/api/.venv/bin/activate
PYTHONPATH=apps/api uvicorn app.main:app --reload --port 8000 > /tmp/api_brave_test.log 2>&1 &
SERVER_PID=$!

echo "Waiting for server to start..."
sleep 5

# Test the search
echo ""
echo "Sending query: 'What is Anthropic Claude?'"
echo ""

curl -N -s -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{
    "session_id": "test-brave-123",
    "messages": [
      {"role": "user", "content": "What is Anthropic Claude?"}
    ],
    "tools": ["web_search"]
  }' | grep -E "(search_method|provider)" | head -3

echo ""
echo ""
echo "Full logs available at: /tmp/api_brave_test.log"
echo "Server PID: $SERVER_PID"
