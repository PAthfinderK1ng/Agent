from src.wiki.client import search_pages, get_page_extract
from src.wiki.evidence import select_top_evidence

if __name__ == "__main__":
    claim = "Albert Einstein was a German-born theoretical physicist."

    # Step1: search
    results = search_pages("Albert Einstein", limit=3)
    print("Search results:")
    print(results)

    # Step1: extracts
    pages = []
    for r in results:
        page = get_page_extract(r["title"])
        if page:
            pages.append(page)

    print("\nPages fetched:", len(pages))
    if pages:
        print("First page title:", pages[0]["title"])
        print("First page text preview:", pages[0]["text"][:120], "...")

    # Step2: evidence selection
    evidences = select_top_evidence(claim, pages, top_k=5, min_score=0.03)
    print("\nTop evidence:")
    for e in evidences:
        print(f"- score={e['score']:.3f} page={e['page']}")
        print(f"  quote: {e['quote']}\n  url: {e['url']}\n")

