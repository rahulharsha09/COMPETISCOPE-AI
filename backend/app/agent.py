from .config import GROQ_API_KEY, GROQ_MODEL
from .memory import recall_events, reflect_events, MemoryUnavailable

def analyze(industry: str, competitor: str, question: str):
    memories = recall_events(industry, f"{competitor}: {question}")
    history = "\n".join(f"- {m['text']}" for m in memories) or "No historical memories were retrieved."
    if not GROQ_API_KEY:
        return {
            "answer": "Groq is not configured. Add GROQ_API_KEY to backend/.env. "
                      "Historical memory retrieval completed; the evidence retrieved is shown below.",
            "memories": memories,
            "mode": "memory-only"
        }
    from groq import Groq
    client = Groq(api_key=GROQ_API_KEY)
    prompt = f'''
You are COMPETISCOPE AI, a cautious competitive intelligence analyst.
Industry: {industry}
Competitor: {competitor}
User question: {question}

Retrieved Hindsight memories:
{history}

Write a concise report with:
1. What is known (facts only)
2. What changed over time
3. Strategic interpretation (label as inference)
4. Possible implications / recommendations
5. Evidence gaps and uncertainty

Never invent facts, dates, prices, or sources. If memories are insufficient, say so.
'''
    completion = client.chat.completions.create(
        model=GROQ_MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.2,
    )
    return {"answer": completion.choices[0].message.content, "memories": memories, "mode": "groq+hindsight"}

def reflect(industry: str, question: str):
    return reflect_events(industry, question)
