"""Evidence extraction and scoring module using Wikipedia extracts."""

import math
import re


def normalize_text(s: str) -> str:
    """
    Normalize text: lowercase, collapse spaces.
    Keeps all characters to support multilingual input.
    """
    if not s:
        return ""
    # Lowercase
    s = s.lower()
    # Collapse multiple spaces
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def clean_token(t: str) -> str:
    """Remove punctuation from token."""
    return re.sub(r"^[^\w]+|[^\w]+$", "", t)

def simple_stem(word: str) -> str:
    """Simple stemming for better recall."""
    word = word.lower()
    if len(word) > 4:
        if word.endswith("s"): word = word[:-1]
        if word.endswith("ed"): word = word[:-2]
        if word.endswith("ing"): word = word[:-3]
        if word.endswith("er"): word = word[:-2]
        if word.endswith("or"): word = word[:-2]
        if word.endswith("ion"): word = word[:-3]
        if word.endswith("ly"): word = word[:-2]
        if word.endswith("al"): word = word[:-2] # biological/biologic
        if word.endswith("ia"): word = word[:-2] # Mammalia/Mammal
        if word.endswith("ic"): word = word[:-2] # Scientific/Scientif
        # Aggressive stemming for classification terms
        if word.startswith("classifi"): return "class"
        if word.endswith("fi"): word = word[:-2] # Classifi/Class
        if word.endswith("fied"): word = word[:-4] # Classified/Class
        if word.endswith("fication"): word = word[:-8] # Classification/Class
    return word

STOPWORDS = {
    "the", "of", "and", "in", "to", "a", "is", "for", "on", "with", "as", "by", "at", "an", "be", 
    "this", "that", "from", "or", "which", "are", "it", "was", "were", "has", "have", "had", "not", 
    "but", "what", "all", "can", "your", "we", "us", "my", "me", "so", "up", "out", "if", "about", 
    "who", "get", "go", "me", "th", "sy", "he", "she", "him", "her", "his", "its", "their", "them",
    "they", "did", "do", "does"
}

def tokenize(s: str) -> list[str]:
    """
    Tokenize text: normalize, remove punctuation, split by space.
    Removes stopwords.
    """
    text = normalize_text(s)
    # Split by whitespace
    raw_tokens = text.split()
    tokens = []
    for t in raw_tokens:
        clean = clean_token(t)
        if len(clean) >= 2:
            stemmed = simple_stem(clean)
            if stemmed not in STOPWORDS:
                tokens.append(stemmed)
    return tokens



def split_into_chunks(text: str, max_len: int = 400) -> list[str]:
    """
    Split text into chunks, respecting Section Headers.
    Keeps section context (e.g., '== History ==') attached to content chunks.
    """
    if not text:
        return []

    # 1. Regex to identify section headers (Wiki style: == Header ==)
    # Baidu might use different markers, but text is mostly plain. 
    # Our client outputs plain text currently.
    # Wiki client output might contain "== Section ==" if explaintext=1 is used.
    
    # We split by headers but keep them.
    # Pattern: (==+ .+? ==+)
    parts = re.split(r"(^==+\s*.+?\s*==+)", text, flags=re.MULTILINE)
    
    sections = []
    current_header = ""
    
    # Re-assemble header + content
    for part in parts:
        part = part.strip()
        if not part:
            continue
            
        if re.match(r"^==+\s*.+?\s*==+$", part):
            current_header = part
        else:
            # Content block
            sections.append((current_header, part))
            # Reset header after attaching (optional, or keep implies 'following')
            # Usually strict section ownership means it applies until next header.
            # But here parts list is sequential.
    
    # Fallback if no headers found (process as single block)
    if not sections and text.strip():
        sections.append(("", text.strip()))

    final_chunks = []

    for header, content in sections:
        # Paragraph split
        raw_paragraphs = [p.strip() for p in re.split(r"\n\s*\n", content) if p.strip()]
        
        # Merge short paragraphs (Infobox rows, lists)
        merged_paragraphs = []
        if raw_paragraphs:
            current_p = raw_paragraphs[0]
            for next_p in raw_paragraphs[1:]:
                # Heuristic: Merge if current is short (<20 words) or next is short
                # This reconnects "Class:" and "Mammalia"
                if len(current_p.split()) < 20 or len(next_p.split()) < 20:
                     current_p += " " + next_p
                else:
                     merged_paragraphs.append(current_p)
                     current_p = next_p
            merged_paragraphs.append(current_p)
        
        for para in merged_paragraphs:
            # Limit chunk size
            # Limit chunk size
            # If paragraph is small enough, append with header
            # Header is prepended ONLY if it exists
            
            # Sub-chunking for very long paragraphs
            sentences = re.split(r"(?<=[.!?。！？])\s+", para) # Added Chinese punctuation support
            
            current_sub = []
            curr_len = 0
            
            for sent in sentences:
                sent = sent.strip()
                if not sent: continue
                
                # If single sentence is huge, forced check
                if len(sent) > max_len:
                    # Flush current
                    if current_sub:
                        chunk_text = " ".join(current_sub)
                        if header: chunk_text = f"[{header}] {chunk_text}"
                        final_chunks.append(chunk_text)
                        current_sub = []
                        curr_len = 0
                    # Add large sentence as its own chunk
                    chunk_text = sent
                    if header: chunk_text = f"[{header}] {chunk_text}"
                    final_chunks.append(chunk_text)
                    continue

                if curr_len + len(sent) > max_len:
                    # Flush
                    chunk_text = " ".join(current_sub)
                    if header: chunk_text = f"[{header}] {chunk_text}"
                    final_chunks.append(chunk_text)
                    current_sub = [sent]
                    curr_len = len(sent)
                else:
                    current_sub.append(sent)
                    curr_len += len(sent)
            
            # Flush remaining
            if current_sub:
                chunk_text = " ".join(current_sub)
                if header: chunk_text = f"[{header}] {chunk_text}"
                final_chunks.append(chunk_text)

    return final_chunks


def score_chunk(claim: str, chunk: str) -> float:
    """
    Calculate relevance score using keyword overlap of unique tokens.
    Score = (shared unique) / sqrt(unique_claim * unique_chunk)
    """
    claim_tokens = set(tokenize(claim))
    chunk_tokens = set(tokenize(chunk))

    if not claim_tokens or not chunk_tokens:
        return 0.0

    common = claim_tokens.intersection(chunk_tokens)
    
    # Boost for Taxonomy/Category info if claim is about classification
    # Heuristic: If claim contains "classified", "mammal", "species" etc.
    # and chunk starts with Categories: or [Infobox
    # Dampen length penalty (power 0.2 instead of 0.5) to key context from long paragraphs
    score = len(common) / (math.sqrt(len(claim_tokens)) * math.pow(len(chunk_tokens), 0.2) + 1e-9)
    
    chunk_lower = chunk.lower()
    if "categories:" in chunk_lower or "[infobox" in chunk_lower or "[short description]" in chunk_lower:
        # Boost specific sections as they are information dense
        score *= 2.5
    
    # Boost taxonomy sections
    tax_keywords = ["kingdom:", "phylum:", "class:", "order:", "family:", "genus:", "species:"]
    if any(k in chunk_lower for k in tax_keywords):
        score *= 2.0
    
    return score



def select_top_evidence(
    claim: str, pages: list[dict], top_k: int = 5, min_score: float = 0.05
) -> list[dict]:
    """
    Select top scoring evidence chunks from a list of pages.
    Ensures diversity by limiting chunks per page.
    """
    all_chunks = []
    max_chunks_per_page = 2
    seen_content = set()

    for page in pages:
        if "disambiguation" in page["title"].lower():
            continue
        title = page.get("title", "Unknown")
        text = page.get("text", "")
        url = page.get("url", "")

        if not text:
            continue

        chunks = split_into_chunks(text)
        
        page_chunks = []
        for chunk_text in chunks:
            # Skip tiny chunks UNLESS they look like Short Descriptions, Categories, or Infobox data
            # "[Short Description] Largest ocean" -> 4 words.
            word_count = len(chunk_text.split())
            if word_count < 10:
                chunk_lower = chunk_text.lower()
                is_special = (
                    "[short description]" in chunk_lower 
                    or "categories:" in chunk_lower
                    or "class:" in chunk_lower
                    or "kingdom:" in chunk_lower
                    or "order:" in chunk_lower
                    or "family:" in chunk_lower
                    or "genus:" in chunk_lower
                    or "phylum:" in chunk_lower
                    or "species:" in chunk_lower
                )
                if not is_special:
                    continue

            score = score_chunk(claim, chunk_text)
            if score >= min_score:
                page_chunks.append(
                    {
                        "page": title,
                        "quote": chunk_text,
                        "url": url,
                        "score": score,
                    }
                )
        
        # Sort chunks from this page by score
        page_chunks.sort(key=lambda x: x["score"], reverse=True)
        
        # Take only the best few unique chunks from this page
        count = 0
        for c in page_chunks:
            if c["quote"] not in seen_content:
                seen_content.add(c["quote"])
                all_chunks.append(c)
                count += 1
            if count >= max_chunks_per_page:
                break

    # Globally rank all chunks by score descending
    all_chunks.sort(key=lambda x: x["score"], reverse=True)

    # Globally rank all chunks by score descending
    all_chunks.sort(key=lambda x: x["score"], reverse=True)

    return all_chunks[:top_k]
