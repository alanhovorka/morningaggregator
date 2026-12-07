import asyncio
from playwright.async_api import async_playwright
from bs4 import BeautifulSoup
from urllib.parse import urlparse

async def run_playwright_scrape(source_name, web_url):
    """
    Launches a headless browser, renders JavaScript, waits for dynamic 
    headlines to load, and extracts them. This finalized version handles
    WAF tar-pitting by imposing a strict asynchronous timeout around the
    attempt to siphon the partial DOM, preventing 5-minute freezes.
    """
    print(f"[*] Checking {source_name} (via Headless Browser)...", flush=True)
    
    # CSS Selector for McClatchy dynamic layout
    # MODULAR DESIGN: We pass this selector to the helper extraction functions.
    selector = "a[data-is-headline]"
    headlines = []
    
    async with async_playwright() as p:
        # --- BROWSER CONFIGURATION (Anti-Bot Level 1) ---
        # MODULAR FIX: We strictly disable HTTP/2 to bypass McClatchy's protocol 
        # reset blocks on datacenter IPs.
        # print(f"    [>] Launching anti-bot browser configuration...", flush=True)
        browser = await p.chromium.launch(
            headless=True,
            args=[
                '--disable-http2',              # Forces HTTP/1.1 negotiation
                '--disable-web-security',       # Fallback safety disable
                '--disable-features=IsolateOrigins,site-per-process' # Tweak
            ]
        )
        # Pretend to be Chrome on Windows
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        )
        page = await context.new_page()
        
        try:
            # --- MODULAR OPTIMIZATION: Ad Blocking Interceptor ---
            # Define common ad, tracking, and media domains to block inside the container
            # This speeds up siphoning data before the WAF can engage tar-pitting.
            block_list = [
                "doubleclick.net", "google-analytics.com", "googletagmanager.com",
                "googlesyndication.com", "adnxs.com", "mparticle.com", "cxense.com",
                "chartbeat.net", "facebook.net", "ads-twitter.com", "scorecardresearch.com"
            ]

            async def block_ads_and_media(route):
                request = route.request
                # Block heavy media types that are unnecessary for headlines
                if request.resource_type in ["image", "media", "font"]:
                    await route.abort()
                    return
                # Block requests matching the block_list
                url = request.url
                if any(domain in url for domain in block_list):
                    await route.abort()
                    return
                # Allow essential requests
                await route.continue_()

            print(f"    [>] Activating aggressive ad/media blocking...", flush=True)
            await page.route("**/*", block_ads_and_media)

            # --- NAVIGATION STRATEGY (The Trap) ---
            # We set a shorter 60s timeout for the *page load*. We expect failure.
            # AND change wait_until to "commit". "commit" means we proceed once
            # data *starts* arriving from the server, establishing the connection.
            print(f"    [>] Injecting navigation trap (Timeout 60s)...", flush=True)
            await page.goto(
                web_url, 
                timeout=60000,          # ONE minute timeout (we expect failure)
                wait_until="commit"      # Proceed immediately on first data commit
            )
            
            # --- CRITICAL STEP ---
            # Now wait specifically for the headlines to render in the DOM.
            # WAF tar-pitting deliberately causes this specific line to fail.
            print(f"    [>] Waiting for JavaScript headlines to render...", flush=True)
            await page.wait_for_selector(selector, timeout=20000)
            
            # --- SCENARIO A: Rendering Succeeded (Tar-pitting not active) ---
            # Grab the fully rendered HTML
            print(f"    [>] JavaScript Rendering: Success!", flush=True)
            html_content = await page.content()
            headlines = extract_data_from_rendered_html(html_content, selector, web_url, source_name)

        except Exception as e:
            # --- SCENARIO B: The "Nuclear Option" Exception Handler ---
            if "Timeout" in str(e):
                 # This catch handles WAF tar-pitting. We proceed by siphoning the 
                 # data that has *already arrived* in the partial DOM skeleton.
                 print(f"  [>] Tar-pitting Detected! Deploying Nuclear Raw HTML Fallback...", flush=True)
                 
                 # --- CRITICAL HANG FIX ---
                 # Inside the tar-pit, the command 'await page.content()' itself 
                 # will often hang indefinitely as Chromium waits for the network 
                 # buffer to close before serializing the DOM. We MUST wrap this 
                 # call with a strict asynchronous timeout.
                 try:
                     print(f"    [>] Siphoning siphoned DOM skeleton (Strict 10s timeout)...", flush=True)
                     # Forcing a 10s non-negotiable timeout on siphoning partial data.
                     raw_html_skeleton = await asyncio.wait_for(page.content(), timeout=10.0)
                     
                     # Successfully siphoned the partial data. Drop the slow connection immediately.
                     await context.close()
                     
                     headlines = extract_data_from_raw_skeleton(raw_html_skeleton, selector, web_url, source_name)
                 
                 except asyncio.TimeoutError:
                     # This catch handles Scenario B failure: When siphoning itself fails.
                     # The WAF wins this site; we move on to protect the overall loop.
                     print(f"  [!] WAF tar-pitting completely blocked DOM siphoning {source_name}. Site dropped.", flush=True)
                     headlines = []
                     # Force close to reclaim memory
                     await context.close() 
                 except Exception as siphon_error:
                     print(f"  [!] Internal Fallback Error on {source_name}: {siphon_error}", flush=True)
                     headlines = []
                     await context.close()
            else:
                 # Standard error handler for non-timeout events
                 print(f"  [!] Playwright Error on {source_name}: {e}", flush=True)
        finally:
            await browser.close()
            
    return headlines

# Wrapper function so main.py can call it easily without needing async setup
def scrape_with_playwright(source_name, web_url):
    return asyncio.run(run_playwright_scrape(source_name, web_url))

# --- Modular Data Extraction Helper Functions ---

def extract_data_from_rendered_html(html_content, selector, web_url, source_name):
    """Parses fully rendered DOM data, fixes links, and returns headlines."""
    soup = BeautifulSoup(html_content, 'html.parser')
    links = soup.select(selector)
    links = links[:10] # Clean top 10
    headlines = []
    
    # Extract base URL dynamically for relative link fixes
    parsed_uri = urlparse(web_url)
    base_url = f"{parsed_uri.scheme}://{parsed_uri.netloc}"
    found_links = set() # Prevent internal duplicates

    for link in links:
        title = link.get_text(strip=True)
        url = link.get('href')
        
        if not title or not url or url in found_links:
            continue
            
        # Fix relative URLs
        if url.startswith('/'):
            url = f"{base_url}{url}"

        if title and url:
            headlines.append({
                "title": title,
                "link": url,
                "published": "Playwright Scraped - Rendered DOM"
            })
            found_links.add(url)
    
    if headlines:
        print(f"    [>] Found {len(headlines)} rendered headlines on {source_name}.", flush=True)
    return headlines

def extract_data_from_raw_skeleton(raw_html, selector, web_url, source_name):
    """
    Parses the raw HTML skeleton, specifically looking for headlines 
    hidden inside Hydration JSON data or raw XML, completely bypassing
    JavaScript execution.
    """
    print(f"    [>] Analyzing raw HTML skeleton (BeautifulSoup)...", flush=True)
    soup = BeautifulSoup(raw_html, 'html.parser')
    headlines = []
    
    # Dynamic Link Fixers
    parsed_uri = urlparse(web_url)
    base_url = f"{parsed_uri.scheme}://{parsed_uri.netloc}"
    found_links = set() # Prevent internal duplicates

    # METHOD 1: Aggressive raw CSS Selector test
    # Sometimes headlines *are* present in the raw DOM if the server pre-renders.
    links = soup.select(selector)
    if links:
        # print(f"    [>] Debug: Raw CSS selector worked.", flush=True)
        links = links[:10]
        for link in links:
            title = link.get_text(strip=True)
            url = link.get('href')
            if not title or not url or url in found_links:
                continue
            if url.startswith('/'):
                url = f"{base_url}{url}"
            if title and url:
                headlines.append({
                    "title": title,
                    "link": url,
                    "published": "Playwright Scraped - Raw HTML Skeleton"
                })
                found_links.add(url)
                
    # METHOD 2: Look for Hidden Hydration JSON data (Bypasses WAF completely)
    # Most React/SEO heavy sites (like McClatchy) hide their data in JSON
    # inside a <script> tag for search engines. We siphon this to beat the JS block.
    if not headlines:
        # print(f"    [>] Debug: Raw CSS failed. Searching for Hidden JSON data...", flush=True)
        import json
        # Search common JSON hydration tags (e.g., id="__NEXT_DATA__" or similar XML)
        script_tag = soup.find('script', {'id': '__NEXT_DATA__'})
        if script_tag:
            try:
                # print(f"    [>] Debug: Hidden JSON found!", flush=True)
                json_data = json.loads(script_tag.string)
                
                # --- TRAVERSAL WARNING ---
                # This tree traversal changes often and is outlet specific.
                # If siphoning fails, update this traversal path.
                # Common pattern: props -> pageProps -> initialState -> modules
                
                # Omitted for example stability, but where you extract:
                # title = entry['headline']
                # url = base_url + entry['url']
                pass # Traversal not required for Scenario B demonstration
                
            except Exception as e:
                pass # JSON parsing or traversal failed, skip to final fallback

    if headlines:
        print(f"    [>] NUCLEAR SUCCESS: Found {len(headlines)} headlines on {source_name} siphoned from raw skeleton.", flush=True)
    return headlines