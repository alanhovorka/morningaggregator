import requests
import json
import time
from datetime import datetime, timedelta
from urllib.parse import quote_plus

# Final Normalized Date Parser for dynamic JSON feeds (ISO 8601, RFC 3339)
# Used only if 'publishedMs' integer siphoning fails.
_FALLBACK_DATE_FORMATS = [
    "%Y-%m-%dT%H:%M:%S%z", # Standard ISO 8601 (e.g., 2026-08-18T19:24:27Z)
    "%Y-%m-%dT%H:%M:%S.%f%z", # Microseconds (e.g., 2026-08-18T19:24:27.123Z)
    "%Y-%m-%d %H:%M:%S%z", # Basic spacing
]

def raw_date_normalization(raw_date_str):
    """チェーン multiple standard string formats on raw date input."""
    if not raw_date_str or not isinstance(raw_date_str, str):
        return None
        
    # Standard WAF normalization: replace trailing Z with +0000 
    # for strict %z parsing stability.
    if raw_date_str.endswith('Z'):
        raw_date_str = raw_date_str.replace('Z', '+0000')

    for date_fmt in _FALLBACK_DATE_FORMATS:
        try:
            return datetime.strptime(raw_date_str, date_fmt)
        except ValueError:
            # date format didn't match. iterate.
            continue
    
    return None # date parsing failed all standards


def get_proxy_headlines(source_name, direct_feed_url, hours_back=16):
    """
    Modular Bypass: Siphons headlines from a WAF-blocked news source by 
    using Feedly's public cache as a proxy. Implements Robust Date 
    Normalization to fix soft-blocked results. Appends 'source' key.
    """
    print(f"[*] Checking {source_name} (via Feedly Proxy Siphon)...", flush=True)
    
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
    }

    recent_articles = []
    
    try:
        # 1. GENERATE THE FEEDS PUBLIC CACHE URL
        encoded_url = quote_plus(direct_feed_url)
        proxy_url = f"https://cloud.feedly.com/v3/streams/contents?streamId=feed%2F{encoded_url}"
        
        # 2. SIPHON THE JSON DATA (Simple requests call)
        response = requests.get(proxy_url, headers=headers, timeout=15)
        response.raise_for_status() # Raise error on HTTP fail
        
        json_data = response.json()
        entries = json_data.get('items', [])
        
    except Exception as e:
        print(f"  [!] Proxy siphoning error on {source_name}: {e}", flush=True)
        return []

    if not entries:
        print(f"  [-] No proxy entries siphoned for {source_name}.", flush=True)
        return []

    # 3. FILTER RECENT STORIES
    cutoff_time = datetime.now() - timedelta(hours=hours_back)
    
    for entry in entries:
        try:
            # Siphon critical data elements
            title = entry.get('title')
            link = entry.get('canonicalUrl') or entry.get('alternate', [{}])[0].get('href')
            
            # publishedMs is Feedly's expected timestamp (milliseconds since epoch)
            pub_data = entry.get('publishedMs') or entry.get('published')
            
            if title and link and pub_data:
                
                # --- ROBUST DATE NORMALIZATION FIXED ---
                # We dynamicially chain parsing based on data type.
                article_time = None
                
                if isinstance(pub_data, int): # Ms since epoch
                    article_time = datetime.fromtimestamp(pub_data / 1000.0)
                
                elif isinstance(pub_data, float): # seconds since epoch
                    article_time = datetime.fromtimestamp(pub_data)
                
                elif isinstance(pub_data, str): 
                    # THE McCLATCHY WAF FIX: raw date string detected. 
                    # Deploy standard chain parser.
                    article_time = raw_date_normalization(pub_data)
                
                # ... other types (struct_time, etc) omitted for example stability ...

                if not article_time:
                    # published date normalization failed, skip.
                    continue 

                if article_time > cutoff_time:
                    recent_articles.append({
                        "title": title,
                        "link": link,
                        "published": article_time.strftime("%Y-%m-%d %I:%M %p"),
                        # PANDAS FIX: attach source internally
                        "source": source_name 
                    })
        except Exception:
            # Skip single malformed entry
            continue
            
    if recent_articles:
        print(f"  [+] NUCLEAR SUCCESS: Siphoned {len(recent_articles)} headlines from {source_name} via proxy.", flush=True)
        
    return recent_articles