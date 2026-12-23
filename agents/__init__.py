"""Free in-workflow agent team.

The same roles as the Claude Code agents in .claude/agents/, run inside GitHub
Actions at no cost: deterministic Python agents, plus the free Groq API for the
creative ones (story writer and story critic) when GROQ_API_KEY is set. Each
LLM agent uses its .claude/agents/<name>.md brief as its system prompt.

    python scripts/run_agents.py --mode production --template groq --idea "..."
"""
