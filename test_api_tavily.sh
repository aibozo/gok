#!/bin/bash
# Test Tavily integration through the API

echo "🔍 Testing Tavily integration through the API..."
echo ""

# Create a session
SESSION_ID=$(curl -s -X POST http://localhost:8000/sessions | python3 -c "import sys, json; print(json.load(sys.stdin)['session_id'])")
echo "Session ID: $SESSION_ID"
echo ""

# Send a chat message that will trigger web search
echo "Sending query: 'What is the relationship between OpenAI and Microsoft?'"
echo ""

curl -N -s -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d "{
    \"session_id\": \"$SESSION_ID\",
    \"message\": \"What is the relationship between OpenAI and Microsoft?\",
    \"tools\": [\"web_search\"]
  }" | while IFS= read -r line; do
    # Parse SSE format
    if [[ $line == data:* ]]; then
        data="${line#data: }"
        event_type=$(echo "$data" | python3 -c "import sys, json; d=json.load(sys.stdin); print(d.get('event', ''))" 2>/dev/null)

        case "$event_type" in
            "orchestrator.event")
                stage=$(echo "$data" | python3 -c "import sys, json; d=json.load(sys.stdin)['data']; print(d.get('stage', ''))" 2>/dev/null)
                if [[ "$stage" == *"WebSearchAgent"* ]]; then
                    echo "✅ WebSearchAgent executed"
                    metadata=$(echo "$data" | python3 -c "import sys, json; d=json.load(sys.stdin)['data']; print(json.dumps(d.get('metadata', {})))" 2>/dev/null)
                    if [[ "$metadata" == *"tavily"* ]]; then
                        echo "🎉 Using Tavily provider!"
                    elif [[ "$metadata" == *"brave"* ]]; then
                        echo "🎉 Using Brave provider!"
                    elif [[ "$metadata" == *"duckduckgo"* ]]; then
                        echo "⚠️  Using DuckDuckGo fallback"
                    fi
                fi
                ;;
            "message.complete")
                echo ""
                echo "✅ Message complete"
                ;;
        esac
    fi
done

echo ""
echo "Test complete!"
