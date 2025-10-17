# Context Injection Setup

> **Update (2025-10-08):** Configuration now comes from `config/default.yaml` plus optional
> `config/local.yaml` overrides. References to `.env` in this document are legacy and will be
> refreshed—follow the YAML workflow documented in `README.md`/`AGENTS.md` for new changes.

## Overview

AGENTS.md serves as Claude's persistent memory, automatically injected into context on:
- New session start
- After `/clear` command
- During context compaction

This ensures Claude always has up-to-date project state without manual reminders.

---

## What We Built

### 1. Enhanced AGENTS.md
**File**: `AGENTS.md`
**Purpose**: Dense, actionable project memory for Claude

**Contains**:
- 🎯 Current Focus (what we're working on now)
- 📍 Project Overview (mission, architecture)
- ⚙️ Configuration (`.env` setup, all API keys)
- 🚫 Code Sprawl Prevention Rules (no new config files!)
- 📊 Implementation Status (what exists vs. what doesn't)
- 🎯 Current Priorities (ranked by value)
- 🐛 Known Issues
- 💡 Context Maintenance Tips (for Claude)
- 📝 Update Log (recent changes)

**Key Principles**:
- Keep it **dense** (no fluff)
- Keep it **current** (update after significant changes)
- Keep it **actionable** (clear next steps)

### 2. Hook Scripts
**Directory**: `.codex/hooks/`

**Files**:
- `session-start.sh` - Injects AGENTS.md content
- `README.md` - Hook documentation and setup instructions

### 3. Configuration Rules
**Documented in AGENTS.md**:
- ✅ Single `.env` file for all config and keys
- ❌ No `.env.local`, `.env.production`, etc.
- ✅ Always use `load_dotenv()`
- ❌ No hardcoded keys

**Current API Keys** (in `.env`):
- `GEMINI_API_KEY` - For LLM
- `TAVILY_API_KEY` - For search
- `BRAVE_API_KEY` - For search (alternative)
- `OPENAI_API_KEY` - For embeddings (optional)
- `NEO4J_PASSWORD` - For graph backend (optional)

---

## How It Works

### Ideal (When Hooks Are Supported)
```
User starts session
    ↓
Claude Code executes .codex/hooks/session-start.sh
    ↓
AGENTS.md content injected into context
    ↓
Claude has full project state automatically
```

### Current (Manual Trigger)
Since Claude Code doesn't yet support automatic hooks at the system level:

**Option 1**: Start sessions with "read AGENTS.md"
```
User: "read AGENTS.md"
Claude: [reads file, gets full context]
```

**Option 2**: Use shell alias
```bash
# Add to ~/.bashrc or ~/.zshrc
alias claude-context='cat AGENTS.md'

# Then before starting Claude:
$ claude-context
# [copy output and paste as first message]
```

**Option 3**: Keyboard shortcut
Set up a keyboard shortcut in your editor/terminal to insert:
```
Read AGENTS.md first for project context
```

---

## Maintaining AGENTS.md

### When to Update

**After significant changes**:
- New features implemented
- Bugs discovered or fixed
- Priorities shifted
- Architecture changes
- New integration gaps found

**Update these sections**:
1. `🎯 Current Focus` - What we're working on now
2. `📝 Update Log` - Add dated entry
3. `🐛 Known Issues` - Add/remove issues
4. `🎯 Current Priorities` - Adjust ranking
5. `📊 Implementation Status` - Move items between sections

### How to Update

**Dense style** (good ✅):
```markdown
## 🎯 Current Focus

**Active**: Implementing URLCache integration into WebSearchAgent
**Status**: Added is_cached() check, testing cache hit rates
**Next**: Emit cache events from IterativeOrchestrator
```

**Verbose style** (bad ❌):
```markdown
## 🎯 Current Focus

We are currently working on integrating the URLCache system into the
WebSearchAgent. This is an important task because the cache exists but
isn't being used, which means we're making redundant fetches...
[continues for 3 paragraphs]
```

### Template for Updates

```markdown
### YYYY-MM-DD
- [✅/🚧/❌] Brief description of what changed
- Key files: file1.py, file2.py
- Impact: What this enables/fixes
```

---

## Verifying Setup

### Test the Hook
```bash
cd /path/to/agentic-kg-starter
.codex/hooks/session-start.sh | head -50
```

Should output:
```
📍 **Context Loaded**: Reading AGENTS.md for persistent project memory...

# AGENTS.md — AI Assistant Persistent Context Memory
[... rest of file ...]
```

### Check Configuration
```bash
# Verify .env exists and has keys
cat .env | grep -E "(GEMINI|TAVILY|BRAVE)_API_KEY"

# Should see (with actual keys):
GEMINI_API_KEY=xxxxx
TAVILY_API_KEY=xxxxx
BRAVE_API_KEY=xxxxx
```

---

## Benefits

### For Claude
- ✅ Always has current project state
- ✅ Knows what's implemented vs. planned
- ✅ Aware of current priorities and focus
- ✅ Can avoid "planning surprise" (building things that exist)
- ✅ Follows code sprawl prevention rules

### For You
- ✅ Don't need to re-explain project structure
- ✅ Claude stays oriented across sessions
- ✅ Reduced context setting overhead
- ✅ More consistent assistance
- ✅ Single source of truth (AGENTS.md)

---

## Future Enhancements

### When Hooks Are Supported
Update `.codex/config.toml`:
```toml
[hooks]
# Auto-inject AGENTS.md on these events
session_start = ".codex/hooks/session-start.sh"
clear = ".codex/hooks/session-start.sh"
compact = ".codex/hooks/session-start.sh"
```

### Additional Hooks
- `pre-commit.sh` - Remind Claude to update AGENTS.md
- `weekly-review.sh` - Check if AGENTS.md is stale
- `health-check.sh` - Verify .env has required keys

---

## Troubleshooting

### Hook doesn't execute
- Check file permissions: `chmod +x .codex/hooks/session-start.sh`
- Verify path is correct: `ls -la .codex/hooks/`
- Check Claude Code supports hooks (may need future update)

### AGENTS.md out of date
- Look at `📝 Update Log` - when was last update?
- Check `🎯 Current Focus` - does it match reality?
- Scan `🐛 Known Issues` - are they still issues?
- **Update immediately** to keep Claude oriented

### Too verbose / losing focus
- Review `💡 Context Maintenance Tips` section
- Follow "dense style" examples
- Remove outdated info, keep only current state
- Aim for <400 lines total

---

## Quick Reference

**Update AGENTS.md after**:
- Implementing a feature
- Discovering a bug
- Completing a milestone
- Shifting priorities

**Keep these sections current**:
- 🎯 Current Focus
- 📝 Update Log
- 🐛 Known Issues
- 🎯 Current Priorities

**Follow these rules**:
- One .env file only
- Always use load_dotenv()
- Audit code before planning
- Keep it dense and actionable

---

**Result**: Claude stays oriented, you save time, project moves faster.
