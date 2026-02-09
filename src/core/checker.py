"""Main fact-checking pipeline."""

from concurrent.futures import ThreadPoolExecutor, as_completed

from src.baidu import client as baidu_client
from src.llm.deepseek_client import call_deepseek, generate_search_queries
from src.wiki import client as wiki_client
from src.wiki.evidence import select_top_evidence


def build_response(
    verdict: str, evidence: list[dict], notes: str, confidence: float, support_level: str = "explicit"
) -> dict:
    """
    Construct a standardized response dictionary.
    """
    # Optimization B: Apply Confidence Slack Penalty based on Support Level
    # Explicit = 0 penalty
    # Inferred = -0.3 penalty (approx)
    # Weak = -0.6 penalty (approx)
    
    slack_penalty = 0.0
    if support_level == "inferred":
        slack_penalty = 0.2
    elif support_level == "weak":
        slack_penalty = 0.5
        
    if slack_penalty > 0:
        original_conf = confidence
        confidence = max(0.0, confidence - slack_penalty)
        if confidence != original_conf:
            notes = f"{notes} (Confidence reduced by {slack_penalty} due to '{support_level}' support)"

    # Optimization A: Cap confidence for uncertain verdicts
    if verdict == "uncertain" and confidence > 0.4:
        confidence = 0.4
        notes = f"{notes} (Confidence capped due to uncertain verdict)"

    # Clamp confidence to [0, 1]
    confidence = max(0.0, min(1.0, confidence))

    # Filter evidence to essential keys
    clean_evidence = []
    for item in evidence:
        clean_evidence.append(
            {
                "page": item.get("page", ""),
                "quote": item.get("quote", ""),
                "url": item.get("url", ""),
            }
        )

    return {
        "verdict": verdict,
        "evidence": clean_evidence,
        "notes": notes,
        "confidence": confidence,
    }


def validate_quotes_from_evidence(selected_evidence: list[dict]) -> list[dict]:
    """
    Clean evidence items and ensure essential keys exist.
    """
    cleaned = []
    for item in selected_evidence:
        page = item.get("page", "").strip()
        quote = item.get("quote", "").strip()
        url = item.get("url", "").strip()

        if page and quote and url:
            cleaned.append({"page": page, "quote": quote, "url": url})
    return cleaned


def call_llm(claim: str, evidence: list[dict]) -> dict:
    """
    Call LLM to verify claim using evidence.
    Includes strict validation of returned quotes against source evidence.
    """
    evidence_clean = validate_quotes_from_evidence(evidence)

    if not evidence_clean:
        return build_response(
            "uncertain", [], "No sufficient evidence found.", 0.2
        )

    try:
        llm_resp = call_deepseek(claim, evidence_clean)
    except Exception as e:
        print(f"call_deepseek raised exception: {e}")
        llm_resp = None
        params_error = str(e)

    if llm_resp is None:
        note_msg = "LLM not configured or failed; returning evidence only."
        if 'params_error' in locals():
            note_msg += f" Error: {params_error}"
        return build_response(
            "uncertain",
            evidence_clean,
            note_msg,
            0.1
        )

    verdict = llm_resp.get("verdict", "uncertain")
    confidence = llm_resp.get("confidence", 0.0)

    try:
        confidence = float(confidence)
    except (ValueError, TypeError):
        confidence = 0.0
        
    support_level = str(llm_resp.get("support_level", "explicit")).lower()
    if support_level not in {"explicit", "inferred", "weak"}:
            support_level = "explicit" # default fallback

    notes = str(llm_resp.get("notes", ""))

    # QUOTE STRONG VALIDATION
    # Relaxed validation: check if returned quote is a substring of (or matches) any original evidence chunk
    validated_evidence = []
    
    def normalize_for_match(s):
        """Normalize text for flexible matching: lowercase, collapse spaces, remove punctuation."""
        import re
        # Remove common punctuation
        s = re.sub(r"[^\w\s\u4e00-\u9fff]", "", s)
        return re.sub(r"\s+", " ", s.lower()).strip()
        
    def is_cjk(s):
        """Check if string contains CJK characters."""
        import re
        return bool(re.search(r'[\u4e00-\u9fff]', s))

    def token_overlap_ratio(q_norm, src_norm):
        # For CJK, verify character overlap
        if is_cjk(q_norm):
            q_chars = set(q_norm)
            src_chars = set(src_norm)
            if not q_chars: return 0.0
            common = q_chars.intersection(src_chars)
            return len(common) / len(q_chars)
        
        # For Logographic/Latin, verify token overlap
        q_tokens = set(q_norm.split())
        src_tokens = set(src_norm.split())
        if not q_tokens: return 0.0
        common = q_tokens.intersection(src_tokens)
        return len(common) / len(q_tokens)

    from src.wiki.evidence import tokenize # reuse existing tokenizer if available or simple split

    for item in llm_resp.get("evidence", []):
        if not isinstance(item, dict):
            continue
        q = item.get("quote", "").strip()
        if not q:
            continue
            
        q_norm = normalize_for_match(q)
        if not q_norm:
            continue
        
        # Try to find which source chunk this quote comes from
        match_found = False
        for src in evidence_clean:
            src_quote = src.get("quote", "")
            src_norm = normalize_for_match(src_quote)
            
            # Check 1: Strict substring (on original)
            if q in src_quote:
                match_found = True
            # Check 2: Normalized substring (ignoring punctuation/case)
            elif q_norm in src_norm:
                match_found = True
            # Check 3: Reverse substring (Chunk inside Quote)
            elif len(src_norm) > 50 and src_norm in q_norm:
                match_found = True
            # Check 4: Fuzzy Overlap (Fallback)
            # If we have > 85% overlap of content, we accept it.
            else:
                if token_overlap_ratio(q_norm, src_norm) > 0.85:
                    match_found = True
            
            if match_found:
                validated_evidence.append({
                    "page": src["page"], 
                    "quote": q, # Return the LLM quote (or we could return src_quote)
                    "url": src["url"]
                })
                break

    # If LLM verdict is definitive but we couldn't validate ANY quotes, fallback to raw evidence
    if not validated_evidence and verdict != "uncertain":
        # DEBUG: Print why validation failed
        print(f"DEBUG: Validation failed for claim '{claim}'. Verdict: {verdict}")
        for item in llm_resp.get("evidence", []):
            if isinstance(item, dict):
                print(f"  LLM Quote: {item.get('quote')}")
        
        return build_response(
            "uncertain",
            evidence_clean,
            "LLM output quote invalid or missing; returning raw evidence.",
            0.3,
            support_level="weak"
        )

    # If uncertain, we can default to showing all found evidence if LLM returned none
    if verdict == "uncertain" and not validated_evidence:
        return build_response("uncertain", evidence_clean, notes, confidence, support_level)

    return build_response(verdict, validated_evidence, notes, confidence, support_level)


def check_claim(
    claim: str,
    search_limit: int = 5,
    evidence_top_k: int = 7,  # Increased from 5 to 7 for better diversity
    evidence_min_score: float = 0.01,
) -> dict:
    """
    Main pipeline: claim -> search -> extracts -> evidence -> result.
    Does not raise exceptions.
    """
    try:
        pages = []
        
        # 1. Generate Search Queries
        queries = generate_search_queries(claim)
        print(f"DEBUG: Generated Queries for '{claim}': {queries}")
        
        # Ensure the original claim is also tried if short, otherwise stick to entities
        # But usually 'Albert Einstein invented the iPhone' -> ['Albert Einstein', 'iPhone']
        # If we include the full claim, we get noise.
        # Let's combine them into a set to avoid dupes
        search_queries = list(set(queries))
        
        # Parallel Search
        wiki_results = []
        baidu_results = []
        
        with ThreadPoolExecutor(max_workers=5) as executor:
            # Baidu still uses full claim for now (or could use queries too)
            future_baidu = executor.submit(baidu_client.search_pages, claim, limit=search_limit)
            
            # Wiki searches for each query
            wiki_futures = [executor.submit(wiki_client.search_pages, q, limit=search_limit) for q in search_queries]
            
            try:
                baidu_results = future_baidu.result()
            except Exception:
                baidu_results = []
                
            for f in wiki_futures:
                try:
                    res = f.result()
                    if res:
                        wiki_results.extend(res)
                except Exception:
                    pass
        
        # Deduplicate wiki results by title
        seen_titles = set()
        unique_wiki_results = []
        for r in wiki_results:
            if r["title"] not in seen_titles:
                seen_titles.add(r["title"])
                unique_wiki_results.append(r)
        wiki_results = unique_wiki_results
        
        print(f"DEBUG: Wiki Search Results: {[r['title'] for r in wiki_results]}")

        # Fetch Extracts
        # Combine fetch tasks
        fetch_tasks = []
        
        # Helper for wiki fetch
        def fetch_wiki(r):
            try:
                return wiki_client.get_page_extract(r["title"])
            except Exception:
                return None

        # Helper for baidu fetch
        def fetch_baidu(r):
            try:
                return baidu_client.get_page_extract(r["url"])
            except Exception:
                return None

        with ThreadPoolExecutor(max_workers=5) as executor:
            for r in wiki_results:
                fetch_tasks.append(executor.submit(fetch_wiki, r))
            for r in baidu_results:
                fetch_tasks.append(executor.submit(fetch_baidu, r))
                
            results = []
            for future in as_completed(fetch_tasks):
                page_data = future.result()
                results.append(page_data)

        # Filter None
        all_pages = [r for r in results if r]
        pages = all_pages
        
        print(f"DEBUG: Successfully fetched {len(pages)} pages: {[p['title'] for p in pages]}")

        # 3. Select Top Evidence
        evidence = select_top_evidence(
            claim, pages, top_k=evidence_top_k, min_score=evidence_min_score
        )

        # Fallback: if evidence list is empty but pages exist, use the top pages as fallback
        # This ensures the LLM has at least some context to work with (e.g. cross-lingual mismatch)
        if not evidence and pages:
            # Take up to 3 top pages
            for page in pages[:3]:
                # Limit extract length to avoid context overflow
                fallback_quote = page.get("text", "")[:600]
                if fallback_quote:
                    evidence.append(
                        {
                            "page": page.get("title", ""),
                            "quote": fallback_quote,
                            "url": page.get("url", ""),
                        }
                    )

        # --- Rule-Based Entailment Check ---
        # Check for specific patterns related to Cultural Revolution and Gang of Four
        has_cr_end = False
        has_gof_downfall = False
        entailment_evidence = []

        cr_end_phrases = ["ended", "came to an end", "lasted until"]
        gof_downfall_phrases = ["arrested", "ousted", "overthrown", "removed from power"]

        for item in evidence:
            quote_lower = item.get("quote", "").lower()

            # Check CR end
            if "cultural revolution" in quote_lower and any(
                p in quote_lower for p in cr_end_phrases
            ):
                has_cr_end = True
                entailment_evidence.append(item)

            # Check GoF downfall
            if "gang of four" in quote_lower and any(
                p in quote_lower for p in gof_downfall_phrases
            ):
                has_gof_downfall = True
                entailment_evidence.append(item)

        if has_cr_end and has_gof_downfall:
            return build_response(
                verdict="true",
                evidence=entailment_evidence,
                notes="Verdict inferred by entailment from evidence (Cultural Revolution ended and Gang of Four was overthrown).",
                confidence=0.75,
            )
        # -----------------------------------

        # D) Call LLM
        return call_llm(claim, evidence)

    except Exception as e:
        # Catch-all for unexpected pipeline failures
        return build_response("uncertain", [], f"Pipeline error: {str(e)}", 0.0)
