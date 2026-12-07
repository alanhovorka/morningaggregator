from curl_cffi import requests
from bs4 import BeautifulSoup
from datetime import datetime
import json

def scrape_html_headlines(source_name, web_url):
    """
    Fetches the main webpage HTML (bypassing WAF with curl_cffi)
    and extracts top headlines using CSS selectors.
    """
    print(f"[*] Checking {source_name} (via HTML Scraping)...", flush=True)
    
    # Define CSS selectors based on McClatchy newspaper layout (targeting article links)
    # We prioritize data-attributes which are generally more stable than random class names.
    selectors = [
        "a[data-is-headline]",              # Modern McClatchy layout
        "h3.headline a",                    # Legacy layout fallback
        "div.package-headline a.headline"   # Secondary fallback
        "article a"                         # Nuclear fallback (everything in an article tag)
    ]
    
    try:
        # Fetch the HTML webpage
        response = requests.get(
            web_url, 
            impersonate="chrome", 
            timeout=20
        )
        
        if response.status_code != 200:
            print(f"  [!] HTTP {response.status_code} - WAF Blocked {source_name} page access.", flush=True)
            return []
            
        soup = BeautifulSoup(response.text, 'html.parser')
        headlines = []
        found_links = set() # To prevent internal duplicates

        # Test selectors until one works
        for selector in selectors:
            links = soup.select(selector)
            
            if links:
                # print(f"    [>] Debug: Using selector '{selector}' - found {len(links)} links", flush=True)
                
                for link in links:
                    title = link.get_text(strip=True)
                    url = link.get('href')
                    
                    if not title or not url or url in found_links:
                        continue
                        
                    # Fix relative URLs if necessary
                    if url.startswith('/'):
                        # Dynamically extract base URL
                        from urllib.parse import urlparse
                        parsed_uri = urlparse(web_url)
                        base_url = f"{parsed_uri.scheme}://{parsed_uri.netloc}"
                        url = f"{base_url}{url}"

                    if title and url:
                        # DATES: HTML scraping is harder than RSS. We can't easily filter by time.
                        # We tag these as 'HTML Scraped' and let main.py's CSV 
                        # deduplication handle the rest.
                        headlines.append({
                            "title": title,
                            "link": url,
                            "published": "HTML Scraped - Top Story"
                        })
                        found_links.add(url)
                        
                        # Limit to the top 10 stories per page to keep the report clean
                        if len(headlines) >= 10:
                            break
                            
            if headlines:
                # If we found headlines with a selector, we stop looking.
                break
                
        if not headlines:
            print(f"  [!] No headlines found using HTML selectors on {source_name}. WAF may be serving dynamic content.", flush=True)

        return headlines
            
    except Exception as e:
        print(f"  [!] HTML Scraping Error on {source_name}: {e}", flush=True)
        return []