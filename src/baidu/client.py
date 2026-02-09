"""Baidu Baike client for fact-checking agent."""

import requests
from bs4 import BeautifulSoup
from urllib.parse import quote, urljoin

BASE_URL = "https://baike.baidu.com"
SEARCH_URL = "https://baike.baidu.com/search/word"


def search_pages(query: str, limit: int = 3) -> list[dict]:
    """
    Search Baidu Baike pages by query.
    Note: Baidu Baike often redirects directly to the item page if an exact match exists.
    """
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }
    
    # Internal helper to perform request
    def _do_search(q):
        params = {"word": q}
        resp = requests.get(SEARCH_URL, params=params, headers=headers, timeout=10, allow_redirects=True)
        return resp
        
    try:
        response = _do_search(query)
        final_url = response.url

        # Check for fallback needed
        # If we are NOT at an item page AND the content seems to show no results or generic search page
        # Baidu sometimes shows "Sorry, not found" in a specific structure, but checking URL is safer
        # If the URL is still the search URL, it means no direct hit.
        
        # If strictly no result (empty list) is found later, we will try fallback.
        # But here we parse first.

        results = []

        # If we ended up at an item page (exact match)
        if "/item/" in final_url:
            soup = BeautifulSoup(response.content, "html.parser")
            title_node = soup.find("h1") or soup.find("title")
            title = title_node.get_text().strip().replace("_百度百科", "") if title_node else query
            results.append({"title": title, "url": final_url})
            return results
            
        # If we are at a search result page (list)
        soup = BeautifulSoup(response.content, "html.parser")
        
        # Targeted selector for Baidu Baike search results
        # Usually inside dl.search-list dd a
        for link in soup.select("dl.search-list dd a"):
             if len(results) >= limit:
                 break
             href = link.get("href")
             text = link.get_text().strip()
             if href and href.startswith("/item/") and text:
                 full_url = urljoin(BASE_URL, href)
                 if any(r["url"] == full_url for r in results):
                    continue
                 results.append({"title": text, "url": full_url})
        
        # Fallback: simple 'a' tag scan if specific selector failed
        if not results:
            for link in soup.find_all("a", href=True):
                href = link["href"]
                # Skip help/admin links
                if href.startswith("/item/") and link.get_text().strip() and "help" not in href:
                    if len(results) >= limit:
                        break
                    full_url = urljoin(BASE_URL, href)
                    if any(r["url"] == full_url for r in results):
                        continue
                    results.append({
                        "title": link.get_text().strip(),
                        "url": full_url
                    })

        # --- Fallback Query Logic ---
        # If still no results and query is long/Chinese, try stripping suffix
        if not results and len(query) > 2:
            # Simple heuristic: remove last 1-2 chars if Chinese sentence-like
            # "四人帮被打倒了" -> "四人帮" (much better chance)
            # Try aggressively taking first 3 chars if length > 3
            fallback_query = query[:3] # "四人帮"
            if len(fallback_query) < len(query):
                response = _do_search(fallback_query)
                if "/item/" in response.url:
                     soup = BeautifulSoup(response.content, "html.parser")
                     title_node = soup.find("h1") or soup.find("title")
                     title = title_node.get_text().strip().replace("_百度百科", "") if title_node else fallback_query
                     results.append({"title": title, "url": response.url})
                else:
                     # Parse list again for fallback
                     soup = BeautifulSoup(response.content, "html.parser")
                     for link in soup.select("dl.search-list dd a"):
                         if len(results) >= limit: break
                         href = link.get("href")
                         text = link.get_text().strip()
                         if href and href.startswith("/item/") and text:
                             full_url = urljoin(BASE_URL, href)
                             if any(r["url"] == full_url for r in results): continue
                             results.append({"title": text, "url": full_url})

        return results

    except Exception as e:
        print(f"Baidu search error: {e}")
        return []


def get_page_extract(url: str) -> dict | None:
    """
    Fetch the summary extract of a Baidu Baike page.
    Includes Basic Info (Infobox) and Categories/Tags.
    """
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }

    try:
        response = requests.get(url, headers=headers, timeout=10)
        response.raise_for_status()
        
        soup = BeautifulSoup(response.content, "html.parser")
        
        # 1. Summary
        summary_node = soup.find("div", class_="lemma-summary")
        if not summary_node:
            # Fallback: try meta description
            meta = soup.find("meta", attrs={"name": "description"})
            summary_text = meta["content"] if meta else ""
        else:
            summary_text = summary_node.get_text(separator="\n").strip()
            
        # 2. Basic Info (Infobox)
        # Usually .basic-info or .basicInfo-block
        infobox_text = ""
        basic_info_node = soup.find("div", class_="basic-info cmn-clearfix") or soup.find("div", class_="basic-info")
        if basic_info_node:
            infobox_items = []
            # Pairs of dt/dd
            dts = basic_info_node.find_all("dt")
            dds = basic_info_node.find_all("dd")
            # Usually they are in order, or interlaced. 
            # Baidu often structures them as left/right columns, but dt/dd are sequential in HTML flow usually
            # Safest is to just iterate names and values if count matches, 
            # or clean text of the whole block
            
            # Simple text extraction of the infobox block often yields "Name Value Name Value" which is readable enough
            # But let's try to be slightly structured: "Name: Value"
            for dt, dd in zip(dts, dds):
                k = dt.get_text().strip().replace("\xa0", "")
                v = dd.get_text().strip()
                infobox_items.append(f"{k}: {v}")
            
            if infobox_items:
                infobox_text = "\n\n[Basic Info]\n" + "\n".join(infobox_items)
                
        # 3. Categories / Tags
        # Often in <dd id="open-tag-item">...
        tag_text = ""
        tags = []
        open_tag_div = soup.find("div", class_="open-tag-title") 
        # Actually Baidu structure varies. Look for common tag container
        # Try finding all links under a "tag" concept
        # Or look for class="taglist"
        
        tag_nodes = soup.select(".open-tag-item span") or soup.select(".taglist a") or soup.select("#open-tag-item span")
        for tag in tag_nodes:
            t = tag.get_text().strip()
            if t:
                tags.append(t)
                
        if tags:
            tag_text = f"\n\nCategories: {', '.join(tags)}"

        # Combine all parts
        full_text = f"{summary_text}{infobox_text}{tag_text}"
            
        # Clean text (remove [1], [2] refs)
        import re
        full_text = re.sub(r"\[\d+\]", "", full_text)
        # Normalize whitespace but keep section breaks
        
        if not full_text.strip():
            return None
            
        title_node = soup.find("h1")
        title = title_node.get_text().strip() if title_node else "Unknown"

        return {
            "title": title,
            "text": full_text,
            "url": url,
            "source": "BaiduBaike"
        }

    except Exception as e:
        print(f"Baidu extract error: {e}")
        return None
