"""Wikipedia API client for fact-checking agent."""

from urllib.parse import quote
import re
import html

import requests


# API Configurations
API_EN = "https://en.wikipedia.org/w/api.php"
PAGE_EN = "https://en.wikipedia.org/wiki/"

API_ZH = "https://zh.wikipedia.org/w/api.php"
PAGE_ZH = "https://zh.wikipedia.org/wiki/"


def _has_chinese(text: str) -> bool:
    """Check if text contains Chinese characters."""
    return any("\u4e00" <= char <= "\u9fff" for char in text)


def search_pages(query: str, limit: int = 5) -> list[dict]:
    """
    Search Wikipedia pages by query.

    Args:
        query: Search query string (claim or entity).
        limit: Maximum number of results to return.

    Returns:
        List of dictionaries with 'title' and 'pageid' keys.
        Returns empty list if API fails or no results found.
    """
    # Determine language preference
    if _has_chinese(query):
        api_url = API_ZH
    else:
        api_url = API_EN
        
    params = {
        "action": "query",
        "list": "search",
        "srsearch": query,
        "srlimit": limit,
        "format": "json",
    }

    headers = {
        "User-Agent": "wiki-factcheck-agent/1.0 (https://github.com/wiki-factcheck-agent)"
    }

    try:
        response = requests.get(
            api_url, params=params, headers=headers, timeout=10
        )
        response.raise_for_status()
        data = response.json()

        search_results = data["query"]["search"]
        results = [
            {"title": result["title"], "pageid": result["pageid"]}
            for result in search_results
        ]
        
        # If no results and query contains non-ASCII (e.g. Chinese), try searching first few chars/words
        # Fallback mechanism mainly for manual queries
        if not results and _has_chinese(query) and len(query) > 2:
             fallback_query = query[:4]
             if fallback_query != query:
                params["srsearch"] = fallback_query
                response = requests.get(api_url, params=params, headers=headers, timeout=10)
                if response.ok:
                    data = response.json()
                    search_results = data.get("query", {}).get("search", [])
                    results = [
                        {"title": r["title"], "pageid": r["pageid"]}
                        for r in search_results
                    ]

        return results
    except Exception as e:
        print(f"search_pages error: {e}")
        return []


def clean_html(text_html: str) -> str:
    """Strip HTML tags and unescape entities."""
    if not text_html:
        return ""
        
    # Mark Infoboxes specifically before stripping tags
    # This helps evidence scoring identify high-quality info
    text_html = re.sub(
        r'<table\s+[^>]*class=["\'][^"\']*infobox[^"\']*["\'][^>]*>', 
        '\n[Infobox]\n<table>', 
        text_html, 
        flags=re.IGNORECASE
    )

    # Remove scripts/styles
    clean = re.sub(r"<(script|style).*?>.*?</\1>", "", text_html, flags=re.DOTALL)
    # Remove HTML tags
    clean = re.sub(r"<[^>]+>", " ", clean)
    # Unescape HTML entities
    clean = html.unescape(clean)
    
    # Try to keep some structural hints? 
    # For now, just space collapsing is fine but be careful not to merge words.
    # Replace newlines with spaces? No, keep paragraphs.
    
    # clean = re.sub(r"\s+", " ", clean).strip() # This destroys paragraph structure!
    
    # Instead, collapse multiple spaces but preserve newlines
    lines = []
    for line in clean.splitlines():
        line = line.strip()
        if line:
            # Collapse internal spaces
            line = re.sub(r"\s+", " ", line)
            lines.append(line)
            
    # Use single newline to join lines. 
    # This prevents short lines (like Infobox rows) from becoming isolated 1-word paragraphs 
    # that get filtered out by the <10 word limit in evidence.py.
    # evidence.py will group them into larger chunks until a double newline or max length is reached.
    return "\n".join(lines)

def get_page_extract(title: str) -> dict | None:
    """
    Fetch the text extract (full text parsed from HTML) of a Wikipedia page.

    Args:
        title: Wikipedia page title.

    Returns:
        Dictionary with 'title', 'text', and 'url' keys.
        Returns None if no extract exists or API fails.
    """
    headers = {
        "User-Agent": "wiki-factcheck-agent/1.0 (https://github.com/wiki-factcheck-agent)"
    }

    # Decide order of attempts
    if _has_chinese(title):
        attempts = [(API_ZH, PAGE_ZH), (API_EN, PAGE_EN)]
    else:
        attempts = [(API_EN, PAGE_EN), (API_ZH, PAGE_ZH)]

    for api_url, page_base_url in attempts:
        # Use action=parse to get full HTML content (no size limit like extracts)
        params = {
            "action": "parse",
            "page": title,
            "prop": "text|categories|properties",
            "redirects": 1,
            "format": "json",
            "variant": "zh-cn" if api_url == API_ZH else None
        }
        # Filter None
        params = {k: v for k, v in params.items() if v is not None}

        try:
            response = requests.get(
                api_url, params=params, headers=headers, timeout=10
            )
            if not response.ok:
                continue

            data = response.json()
            if "error" in data:
                print(f"Parse error for {title}: {data['error']}")
                continue
                
            parse = data.get("parse", {})
            if not parse:
                continue
            
            page_title = parse.get("title", title)
            text_html = parse.get("text", {}).get("*", "")
            
            if not text_html:
                continue
                
            # --- 0. Extract PageProps (Short Description) ---
            short_desc = ""
            if "properties" in parse:
                # prop=properties returns list of props
                # We look for 'wikibase-shortdesc' in the properties list?
                # Format of prop=properties in action=parse is a list of dicts [{'name':..., '*'}, ...]
                props = parse["properties"]
                for p in props:
                    if p.get("name") == "wikibase-shortdesc":
                        short_desc = f"\n\n[Short Description]\n{p.get('*')}"
                        break

            # --- 1. Extract Categories ---
            cat_text = ""
            if "categories" in parse:
                cats = [
                    c["*"].replace("Category:", "").replace("Category:", "") 
                    for c in parse["categories"] 
                    if "*" in c
                ]
                if cats:
                    cat_text = f"\n\nCategories: {', '.join(cats)}"
            
            # --- 2. Extract Infobox (Try to locate it in HTML) ---
            # Parsing HTML infobox is harder than Wikitext.
            # But we have FULL text now.
            # The HTML contains the Infobox text rendered.
            # So simple HTML stripping will include "Boiling point 100 C" naturally!
            # We don't need special Wikitext extraction for Infobox anymore.
            # The structured infobox text will be part of the clean text.
            
            full_clean_text = clean_html(text_html)
            
            # --- 2. Extract Info from Short Description if available ---
            # Try to push Short Desc to the top so it's in the first chunk
            
            # Also, manually extract Infobox lines if possible from HTML 
            # (simple heuristic: table with class Infobox)
            # But clean_html strips tables to text. 
            # The structure is lost but text remains.
            
            # Append Short Desc and Categories
            full_text = short_desc + "\n" + full_clean_text + cat_text
            
            encoded_title = quote(page_title.replace(" ", "_"), safe="")

            return {
                "title": page_title,
                "text": full_text,
                "url": f"{page_base_url}{encoded_title}",
            }
        except Exception as e:
            print(f"get_page_extract attempt failed for {api_url}: {e}")
            continue

    return None
