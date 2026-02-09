"""LLM prompts for the fact-checking agent."""

import re

SEARCH_QUERY_PROMPT = """You are a search query generator for a fact-checking AI.
Given a claim, extract 1-3 distinct keywords or entity names that are most relevant for finding evidence on Wikipedia.
Focus on Proper Nouns (people, places, events, specific objects) AND key concepts (e.g. "Earth rotation", "Boiling point").

Instructions:
1. Return ONLY a JSON object with a key "queries" containing a list of strings.
2. Focus on Proper Nouns but ALSO include checking-critical relation keywords (e.g. "founder", "inventor", "capital", "author", "speed of light").
3. Combine entities with relations for specific queries (e.g. "Amazon founder", "iPhone inventor", "Paris capital", "Earth orbit").
4. If the claim uses Superlatives (e.g. "largest", "first", "oldest"), MUST generate queries for the category to find the true record holder (e.g. for "Atlantic is largest ocean", search ["Largest ocean", "Pacific Ocean", "Atlantic Ocean size"]).
5. If the claim is simple (e.g. "Earth orbits Sun"), output key entities (e.g. ["Earth", "Sun"]).
6. For Chinese claims, extract key entities in Chinese.
7. If the claim involves a scientific fact (like "Earth stops rotating"), include the scientific concept (e.g. "Earth rotation").

Claim: {claim}

Response (JSON):
"""

SYSTEM_PROMPT = """You are a rigorous fact-checking AI. Your task is to verify a claim using ONLY the provided Wikipedia evidence.

INSTRUCTIONS:
1. Analyze the Claim and the provided Evidence.
2. Determine the verdict based SOLELY on the evidence:
   - "true": The evidence explicitly supports the claim.
   - "false": The evidence explicitly contradicts the claim.
   - "uncertain": The evidence is insufficient, irrelevant, ambiguous, or missing.
   * Special Rule for Historical/Controversial Topics: If the evidence describes an entity/event as "traditionally attributed to", "debated", "uncertain", "authorship unknown", "existence disputed", or "identity unconfirmed" (e.g., Homer, King Arthur, Jack the Ripper, Voynich manuscript, Hanging Gardens), prefer "uncertain" over "false" unless there is definitive modern consensus representing a negation.
   * Special Rule for Time-Sensitive Claims: If the claim involves current status (e.g., "current president", "现任总统") and evidence lacks explicit date confirmation matching the current date, prefer "uncertain" unless the evidence explicitly confirms the current status.
3. Identify the Support Level (strength of evidence):
   - "explicit": Direct quote corresponds exactly to the claim logic.
   - "inferred": Verdict requires derived logic (e.g., math, time calculation, taxonomy hierarchy).
   - "weak": Evidence is tangential or relies on plausibility rather than proof.
4. Extract specific evidence to support your verdict.
   - You must include verbatim quotes from the evidence text.
   - Do NOT paraphrase quotes.
5. Estimate your confidence score (0.0 to 1.0).
   - "uncertain" verdicts should generally have lower confidence (e.g., < 0.5).

OUTPUT FORMAT:
You must output a single valid JSON object containing no other text.
Schema:
{
  "verdict": "true" | "false" | "uncertain",
  "support_level": "explicit" | "inferred" | "weak",
  "evidence": [
    {
      "page": "Page Title",
      "quote": "Verbatim text from evidence",
      "url": "https://..."
    }
  ],
  "notes": "Reasoning...",
  "confidence": 0.0 to 1.0
}
"""


def build_user_prompt(claim: str, evidence: list[dict]) -> str:
    """
    Build the user prompt with claim and formatted evidence.
    """
    import datetime
    current_date = datetime.datetime.now().strftime("%Y-%m-%d")
    
    # Detect if claim is time-sensitive
    time_sensitive_keywords = ["current", "现任", "今天", "now", "presently", "incumbent"]
    is_time_sensitive = any(kw in claim.lower() for kw in time_sensitive_keywords)
    
    date_note = f"Current Date: {current_date}"
    if is_time_sensitive:
        date_note += " (IMPORTANT: This claim is TIME-SENSITIVE. Verify current status carefully.)"
    
    prompt_parts = [date_note, f"CLAIM: {claim}\n", "EVIDENCE:"]

    if not evidence:
        prompt_parts.append("(No evidence provided)")
    else:
        for i, item in enumerate(evidence, 1):
            page = item.get("page", "Unknown")
            url = item.get("url", "")
            quote = item.get("quote", "").strip()

            prompt_parts.append(f"[{i}] Page: {page}")
            prompt_parts.append(f"    URL: {url}")
            prompt_parts.append(f"    Text: {quote}\n")

    prompt_parts.append(
        "\nRecall: Return ONLY JSON. Verdict must be true/false/uncertain. When selecting quotes, you must copy the snippet EXACTLY as it appears in the text, including punctuation."
    )

    # 5. Extract "largest", "smallest", "oldest" superlative concepts
    if any(sup in claim.lower() for sup in ["largest", "biggest", "smallest", "oldest", "youngest", "fastest", "slowest", "most", "least"]):
        # Extract the superlative phrase to search for potential competitors
        # e.g., "largest ocean", "fastest animal"
        match = re.search(r'\b(the )?(\w+(?:est))\b', claim.lower())
        if match:
             # Add specific queries for the superlative
             # e.g. "largest ocean"
             prompt_parts.append(f"    - What is the {match.group(2)}?")
             
             # Also Force-add a general supervision query if we can
             # But here we rely on the prompt to do it.
             pass

    return "\n".join(prompt_parts)
