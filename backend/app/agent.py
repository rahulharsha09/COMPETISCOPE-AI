import re

from .config import GROQ_API_KEY, GROQ_MODEL
from .memory import recall_events, reflect_events, MemoryUnavailable


_SAMPLE_TEST_MARKERS = (
    re.compile(r"\bsample\s+data\s*:\s*true\b", re.IGNORECASE),
    re.compile(r"\bis[_ ]sample\s*[:=]\s*true\b", re.IGNORECASE),
    re.compile(r"\bsource\s*:\s*sample\s+data\b", re.IGNORECASE),
    re.compile(r"\b(?:sample|test)\s+(?:event|record|fixture|data)\s*[:=]", re.IGNORECASE),
    re.compile(r"\b(?:example\.com|example\.org|example\.net)/sample(?:/|\b)", re.IGNORECASE),
)
_INTERNAL_COMPETISCOPE_TEST = re.compile(
    r"\bCOMPETISCOPE\s+Test\s+Competitor\b",
    re.IGNORECASE,
)


def _is_sample_or_test_memory(memory):
    memory_type = str(memory.get("type", ""))
    text = str(memory.get("text", ""))
    if memory_type.strip().lower() in {"sample", "test", "synthetic"}:
        return True
    if _INTERNAL_COMPETISCOPE_TEST.search(text):
        return True
    return any(marker.search(text) for marker in _SAMPLE_TEST_MARKERS)


def _insufficient_evidence_answer(sample_count):
    if sample_count:
        return (
            "There is insufficient real-world competitor evidence for a competitive assessment. "
            f"All {sample_count} retrieved memory record(s) were identified as sample, synthetic, or test data "
            "and were excluded from the assessment. They do not establish actual competitor business activities."
        )
    return "There is insufficient retrieved evidence for a competitive assessment."


def analyze(industry: str, competitor: str, question: str):
    memories = recall_events(industry, f"{competitor}: {question}")
    if not memories:
        return {
            "answer": "There is insufficient real-world competitor evidence for a competitive assessment. No historical memories were retrieved.",
            "memories": [],
            "mode": "memory-only",
        }
    sample_memories = [memory for memory in memories if _is_sample_or_test_memory(memory)]
    evidence_memories = [memory for memory in memories if not _is_sample_or_test_memory(memory)]

    # Do not send sample-only evidence to a model that might mistake it for a real event.
    if memories and not evidence_memories:
        return {
            "answer": _insufficient_evidence_answer(len(sample_memories)),
            "memories": memories,
            "mode": "memory-only",
        }

    sample_note = (
        f"Excluded {len(sample_memories)} retrieved sample/test/synthetic record(s) from analysis."
        if sample_memories else "No records were flagged as sample/test data."
    )
    if not GROQ_API_KEY:
        if not evidence_memories:
            return {
                "answer": _insufficient_evidence_answer(0)
                + " Groq is not configured, so no model assessment was generated.",
                "memories": memories,
                "mode": "memory-only",
            }
        return {
            "answer": (
                "Groq is not configured. Add GROQ_API_KEY to backend/.env. "
                "Historical memory retrieval completed. " + sample_note + " "
                "Remaining records are not independently verified; treat their claims as unverified unless "
                "the retrieved record itself provides supporting source evidence."
            ),
            "memories": memories,
            "mode": "memory-only",
        }

    history = "\n".join(
        f"- Type: {memory.get('type', 'memory')}; retrieved text: {memory.get('text', '')}"
        for memory in evidence_memories
    ) or "No non-sample historical memories were retrieved."
    from groq import Groq

    prompt = f"""
You are COMPETISCOPE AI, a cautious competitive-intelligence analyst.
Industry: {industry}
Competitor: {competitor}
User question: {question}

Evidence handling:
- {sample_note}
- Sample, synthetic, fixture, and internal test records are not evidence of actual business activity. They have been omitted from the evidence below; never infer real activity from them.
- A record not marked as sample is not automatically verified. Do not call a claim verified unless the retrieved text contains specific supporting source evidence. Identify source details exactly as supplied and state when they have not been independently verified.
- Use only claims directly supported by the retrieved text. Do not invent products, partnerships, vehicle telemetry integrations, regulatory priorities, market movements, deployment plans, dates, or strategic intentions.
- Separate directly supported facts, clearly labeled inferences, and unknowns. Prefix every strategic interpretation with `Inference:` and cite the supporting retrieved evidence. Do not make an inference when that evidence is absent.
- If there is insufficient real-world evidence, say so plainly and do not provide a competitive assessment.

Retrieved non-sample records:
{history}

Return concise sections titled Evidence classification, Facts, Inferences, and Unknowns. Distinguish source-reported claims from independently verified facts.
"""
    # The installed Groq SDK supports context-manager cleanup; it closes the client
    # on both successful inference and exceptions raised by the API request.
    with Groq(api_key=GROQ_API_KEY) as client:
        completion = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,
        )
    return {"answer": completion.choices[0].message.content, "memories": memories, "mode": "groq+hindsight"}


def reflect(industry: str, question: str):
    guarded_question = (
        f"{question}\n\n"
        "Competitive-intelligence evidence rules: distinguish facts, supported inferences, and unknowns. "
        "Do not treat sample, synthetic, fixture, or internal test memories as real competitor activity. "
        "Do not call a non-sample record verified solely because it is not marked as sample. "
        "Only state source-supported facts; label each strategic interpretation as an inference and cite its evidence. "
        "Do not invent products, partnerships, vehicle telemetry integrations, regulatory priorities, market movements, "
        "deployment plans, or strategic intentions. If the available memories are only sample/test records or otherwise "
        "lack real-world evidence, state that there is insufficient evidence for a competitive assessment."
    )
    return reflect_events(industry, guarded_question)
