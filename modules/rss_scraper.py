import feedparser
from curl_cffi import requests
from datetime import datetime, timedelta
import time

def get_recent_articles(source_name, feed_url, hours_back=16):
    """
    Fetches an RSS feed using curl_cffi to perfectly spoof Chrome's TLS 
    fingerprint, bypassing aggressive WAFs (like those on standard WordPress sites).
    Appends the required 'source' key internally.
    """
    print(f"[*] Checking {source_name} (WAF Spoofing)...", flush=True)
    
    try:
        # Anti-bot: Impersonate the network fingerprint of Google Chrome
        response = requests.get(
            feed_url, 
            impersonate="chrome", 
            timeout=20
        )
        
        if response.status_code != 200:
            print(f"  [!] HTTP {response.status_code} - Spoofing failed on {source_name}", flush=True)
            return []
            
        # Pass the raw text into feedparser
        feed = feedparser.parse(response.text)
        
    except Exception as e:
        print(f"  [!] Timeout or Network Error on {source_name}: {e}", flush=True)
        return []
        
    recent_articles = []
    cutoff_time = datetime.now() - timedelta(hours=hours_back)
    
    for entry in feed.entries:
        try:
            # RSS date logic
            if hasattr(entry, 'published_parsed') and entry.published_parsed:
                article_time = datetime.fromtimestamp(time.mktime(entry.published_parsed))
                
                if article_time > cutoff_time:
                    recent_articles.append({
                        "title": entry.title,
                        "link": entry.link,
                        "published": article_time.strftime("%Y-%m-%d %I:%M %p"),
                        # PANDAS FIX: attach source internally
                        "source": source_name 
                    })
        except Exception:
            # Skip malformed entries
            continue
            
    print(f"    [+] Found {len(recent_articles)} recent stories on {source_name}.", flush=True)
            
    return recent_articles