#!/usr/bin/env python3
"""Test Gemini thinking mode directly"""

from google import genai
from google.genai import types
from config import CONFIG

api_key = CONFIG.llm.gemini_api_key
model = CONFIG.llm.gemini_model
thinking_budget = int(CONFIG.llm.thinking_budget or -1)

if not api_key:
    raise RuntimeError("Gemini API key not configured. Set llm.gemini_api_key in config/local.yaml.")

print(f"Model: {model}")
print(f"Thinking budget: {thinking_budget}")
print(f"API key: {'SET' if api_key else 'NOT SET'}\n")

client = genai.Client(api_key=api_key)

# Test without thinking
print("=== Test 1: WITHOUT thinking config ===")
contents = [types.Content(role="user", parts=[types.Part(text="what is 3+3")])]
response1 = client.models.generate_content(model=model, contents=contents)
print(f"Answer: {response1.text}\n")

# Test WITH thinking
print(f"=== Test 2: WITH thinking config (budget={thinking_budget}) ===")
contents = [types.Content(role="user", parts=[types.Part(text="what is 3+3")])]
config = types.GenerateContentConfig(
    thinking_config=types.ThinkingConfig(thinking_budget=thinking_budget)
)
response2 = client.models.generate_content(model=model, contents=contents, config=config)
print(f"Answer: {response2.text}\n")

# Test with explicit prompt
print(f"=== Test 3: WITH thinking + explicit prompt ===")
contents = [types.Content(role="user", parts=[types.Part(text="what is 11+11? Think step by step.")])]
config = types.GenerateContentConfig(
    thinking_config=types.ThinkingConfig(thinking_budget=thinking_budget)
)
response3 = client.models.generate_content(model=model, contents=contents, config=config)
print(f"Answer: {response3.text}\n")
