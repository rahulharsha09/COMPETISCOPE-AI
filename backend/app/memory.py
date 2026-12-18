from .config import HINDSIGHT_API_KEY, HINDSIGHT_BASE_URL, HINDSIGHT_BANK_PREFIX

class MemoryUnavailable(RuntimeError):
    pass

def bank_id_for(industry: str) -> str:
    slug = "".join(c.lower() if c.isalnum() else "-" for c in industry).strip("-")
    return f"{HINDSIGHT_BANK_PREFIX}-{slug}"

def get_client():
    if not HINDSIGHT_API_KEY:
        raise MemoryUnavailable("HINDSIGHT_API_KEY is not configured. Add it to backend/.env.")
    try:
        from hindsight_client import Hindsight
        return Hindsight(base_url=HINDSIGHT_BASE_URL, api_key=HINDSIGHT_API_KEY)
    except Exception as exc:
        raise MemoryUnavailable(f"Could not initialize Hindsight client: {exc}") from exc

def _retain_event_with_client(client, event):
    bank = bank_id_for(event.industry)
    collection_method = "sample" if event.is_sample else getattr(event, "collection_method", "automatic")
    summary_label = "User-written summary" if collection_method == "manual" else "Summary"
    content = (
        f"Source-attributed intelligence event. Industry: {event.industry}. "
        f"Competitor: {event.competitor_name}. Type: {event.event_type}. "
        f"Collection method: {collection_method}. Title: {event.title}. "
        f"{summary_label}: {event.summary}. "
        f"Published: {event.published_at}. Source: {event.source_name}. "
        f"Source URL: {event.source_url}. Sample data: {event.is_sample}."
    )
    try:
        client.create_bank(bank_id=bank, name=f"COMPETISCOPE – {event.industry}")
    except Exception:
        # Existing bank is expected on subsequent requests; retain will report real failures.
        pass
    client.retain(
        bank_id=bank,
        content=content,
        context="Source metadata and summary only; not independently verified",
    )
    return bank

def retain_event(event):
    client = get_client()
    try:
        return _retain_event_with_client(client, event)
    finally:
        client.close()

def recall_events(industry: str, query: str):
    client = get_client()
    try:
        result = client.recall(bank_id=bank_id_for(industry), query=query, max_tokens=3000, budget="mid")
        return [{"type": getattr(m, "type", "memory"), "text": m.text} for m in result.results]
    finally:
        client.close()

def reflect_events(industry: str, query: str):
    client = get_client()
    try:
        result = client.reflect(bank_id=bank_id_for(industry), query=query, budget="mid")
        based_on = getattr(result, "based_on", None) or []
        return {"text": result.text, "based_on": [str(x) for x in based_on]}
    finally:
        client.close()
