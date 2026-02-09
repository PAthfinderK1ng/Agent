
import requests
import re
import html

def clean_wikitext(text):
    # Remove comments
    text = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    # Remove references <ref>...</ref>
    text = re.sub(r"<ref.*?>.*?</ref>", "", text, flags=re.DOTALL)
    # Remove references <ref ... />
    text = re.sub(r"<ref.*?>", "", text)
    
    # Remove templates {{...}} - Recursive is hard, simple approach
    # We'll just remove {{Cite...}} and others roughly
    # But Infobox is a template {{Infobox...}} we want to KEEP the content?
    # Actually, client.py extracts Infobox separately.
    # We mainly want the text.
    
    # Remove Tables {| ... |}
    text = re.sub(r"\{\|.*?\|\}", "", text, flags=re.DOTALL)
    
    # Links [[Target|Label]] -> Label
    text = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]+)\]\]", r"\1", text)
    
    # Bold/Italic ''
    text = re.sub(r"''+", "", text)
    
    # Headers == ... ==
    text = re.sub(r"(=+)\s*(.*?)\s*\1", r"\2", text)
    
    return text

def test_query_revisions():
    url = "https://en.wikipedia.org/w/api.php"
    params = {
        "action": "query",
        "prop": "revisions",
        "titles": "Water",
        "rvprop": "content",
        # "rvsection": 0, # Remove this to get full text
        "format": "json",
        "redirects": 1
    }
    
    print("Fetching Water via action=query&prop=revisions (Full Text)...")
    headers = {
        "User-Agent": "wiki-factcheck-agent/1.0 (test script)"
    }
    resp = requests.get(url, params=params, headers=headers)
    
    # Check status
    if resp.status_code != 200:
        print(f"Failed with status {resp.status_code}")
        print(resp.text[:500])
        return

    try:
        data = resp.json()
    except Exception as e:
        print("JSON Decode Error. Content snippet:")
        print(resp.text[:500])
        return
    
    pages = data.get("query", {}).get("pages", {})
    page = next(iter(pages.values()))
    
    content = page.get("revisions", [{}])[0].get("*", "")
    print(f"Fetched Wikitext length: {len(content)}")
    
    cleaned = clean_wikitext(content)
    print(f"Cleaned Text length: {len(cleaned)}")
    
    # Search for keywords
    print(f"'100': {'100' in cleaned}")
    print(f"'boil': {'boil' in cleaned.lower()}")
    
    # Snippet
    idx = cleaned.lower().find("boiling point")
    if idx != -1:
        print("--- Found 'Boiling point' ---")
        print(cleaned[idx:idx+200])

if __name__ == "__main__":
    test_query_revisions()
