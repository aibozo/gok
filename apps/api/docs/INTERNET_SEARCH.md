# Internet Search Integration

The agentic knowledge graph system now supports real internet search via multiple providers.

## Supported Providers

The system tries providers in this order:

### 1. **Tavily AI** (Recommended) ⭐
- **Best for:** AI agents, research-focused queries
- **Free tier:** 1,000 searches/month
- **Features:** High-quality results, automatic content extraction, source citations
- **Setup:** Get API key at https://tavily.com
```bash
export TAVILY_API_KEY=your_key_here
```

### 2. **Brave Search**
- **Best for:** Privacy-focused, general web search
- **Free tier:** 2,000 searches/month
- **Features:** Privacy-focused, no user tracking, comprehensive results
- **Setup:** Get API key at https://brave.com/search/api/
```bash
export BRAVE_API_KEY=your_key_here
```

### 3. **DuckDuckGo** (Fallback)
- **Best for:** Quick searches without API keys
- **Free:** No API key required
- **Limitations:** Rate-limited, basic HTML parsing
- **Setup:** Works automatically as fallback

## Quick Start

### Option A: Use Tavily (Recommended for production)

1. Sign up at https://tavily.com
2. Get your API key
3. Set environment variable:
```bash
export TAVILY_API_KEY=your_key_here
export LLM_PROVIDER=gemini
export GEMINI_API_KEY=your_gemini_key
```

4. Run the system:
```bash
python scripts/e2e_demo.py
```

### Option B: Use Brave Search

1. Sign up at https://brave.com/search/api/
2. Get your API key
3. Set environment variable:
```bash
export BRAVE_API_KEY=your_key_here
```

### Option C: Use DuckDuckGo (No API key)

Just run the system! DuckDuckGo works automatically as a fallback.

## How It Works

### Search Flow

```
User Query → WebSearchAgent
    ↓
    ├─ Try Tavily (if TAVILY_API_KEY set)
    ├─ Try Brave (if BRAVE_API_KEY set)
    ├─ Try DuckDuckGo (fallback)
    └─ Fall back to offline docs (if all fail)
    ↓
Search Results → LLM Context
    ↓
LLM extracts relationships → Knowledge Graph
```

### Search Result Format

Each search result includes:
- **Title**: Page/article title
- **URL**: Source URL (used in `source_url` field)
- **Snippet**: Relevant text excerpt
- **Source**: Domain/hostname
- **Published Date**: When available

Results are formatted for LLM context like this:
```
[Article Title]
Source: example.com
Date: 2024-01-15
URL: https://example.com/article
Snippet: Relevant text from the article...
```

## Agent Memory Integration

The WebSearchAgent learns from search patterns:
- Successful query reformulations
- Relevant vs irrelevant results
- Source quality patterns
- Domain expertise

Memory is session-specific and persisted in `.data/memory/{session_id}/web_search.json`.

## System Prompt

The system prompt now includes:

1. **Internet access awareness**: "You are a research assistant with internet access"
2. **Source credibility guidelines**: Confidence scoring based on source type
3. **Knowledge extraction patterns**: Business, political, geographic relationships
4. **Best practices**: Cite URLs, extract multiple relationships, include dates

## Testing Internet Search

### Test with stub LLM (offline search only):
```bash
pytest tests/test_multi_agent_integration.py -v
```

### Test with real LLM and internet search:
```bash
export TAVILY_API_KEY=your_key_here
export GEMINI_API_KEY=your_key_here
python scripts/e2e_demo.py
```

### Verify search provider:
```bash
python -c "from app.services.tools.internet_search import get_search_provider; print(get_search_provider())"
```

Expected output:
- `tavily` if TAVILY_API_KEY is set
- `brave` if BRAVE_API_KEY is set
- `duckduckgo` otherwise

## Environment Variables

| Variable | Description | Required | Default |
|----------|-------------|----------|---------|
| `TAVILY_API_KEY` | Tavily AI API key | No | - |
| `BRAVE_API_KEY` | Brave Search API key | No | - |
| `LLM_PROVIDER` | LLM provider (gemini/openai) | Yes | stub |
| `GEMINI_API_KEY` | Gemini API key | For real search | - |

## Example: Building a Knowledge Graph

```bash
# Start with internet search enabled
export TAVILY_API_KEY=your_key_here
export GEMINI_API_KEY=your_key_here

# Run demo
python scripts/e2e_demo.py
```

Example query:
```
"What is the relationship between OpenAI and Microsoft?"
```

The system will:
1. Search the internet for recent information
2. Find articles about their partnership, investment, collaboration
3. Extract structured relationships:
   - Microsoft → INVESTED_IN → OpenAI (confidence: 0.95)
   - Microsoft → PARTNERS_WITH → OpenAI (confidence: 0.9)
   - OpenAI → USES → Azure (confidence: 0.9)
4. Store in knowledge graph with source URLs

## Monitoring & Debugging

### Check search method used:
Agent results include metadata:
```json
{
  "metadata": {
    "search_method": "tavily",  // or "brave", "duckduckgo", "offline"
    "provider": "tavily",
    "k": 5
  }
}
```

### View search logs:
```bash
# Logs show search provider and results
INFO:app.services.agents.web_search_agent:WebSearchAgent: trying internet search via tavily
INFO:app.services.agents.web_search_agent:WebSearchAgent: internet search (tavily) returned 5 results
```

## API Rate Limits

### Tavily
- Free: 1,000 searches/month
- Paid: Custom limits

### Brave
- Free: 2,000 searches/month
- Rate limit: ~1 req/second

### DuckDuckGo
- Unofficial API, no guarantees
- Rate-limited by IP
- May require User-Agent headers

## Best Practices

1. **Use Tavily for production**: Best quality, designed for AI agents
2. **Cache aggressively**: Reuse search results within sessions
3. **Monitor rate limits**: Track API usage to avoid hitting limits
4. **Fallback gracefully**: System auto-falls back to offline search
5. **Cite sources**: Always include URLs in knowledge extraction

## Troubleshooting

### "All search providers failed"
- Check API keys are set correctly
- Verify internet connectivity
- Check provider status pages
- DuckDuckGo fallback may be rate-limited

### "Using offline document search"
- No API keys configured (expected behavior)
- All internet providers failed
- Rate limits exceeded

### "Internet search returned 0 results"
- Query may be too specific
- Try broader search terms
- Check if query is in English (providers work best with English)

## Future Enhancements

Potential additions:
- [ ] Academic paper search (arXiv, Semantic Scholar)
- [ ] News-specific APIs (NewsAPI, GDELT)
- [ ] RSS feed integration
- [ ] Wikipedia API
- [ ] Perplexity AI integration
- [ ] Embedding-based search for offline docs
