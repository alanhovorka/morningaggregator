import json
import os
import pandas as pd
import re
from datetime import datetime, timedelta
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

# Load environment variables from the .env file
from dotenv import load_dotenv
load_dotenv()

from modules.rss_scraper import get_recent_articles
from modules.playwright_scraper import scrape_with_playwright
from modules.proxy_feed_scraper import get_proxy_headlines

CSV_FILE = "master_article_database.csv"
MD_FILE = "competitor_morning_report.md"

# ==========================================================
# EMAIL CONFIGURATION
# ==========================================================
SEND_EMAIL = True
SMTP_SERVER = "smtp.gmail.com"  # Change to smtp.office365.com if using Outlook
SMTP_PORT = 587
# The account sending the email
SENDER_EMAIL = "alanhovorka94@gmail.com" 
# Safely pulling the 16-digit app password from the .env file
SENDER_PASSWORD = os.getenv('EMAIL_APP_PASSWORD') 
# The recipient MUST be your work email connected to Microsoft 365/Power Automate
TARGET_EMAIL = "ahovorka@postandcourier.com"

# ==========================================================
# PRIORITY KEYWORDS
# ==========================================================
PRIORITY_KEYWORDS = [
    r'murder', r'manslaughter', r'homicide', r'death', r'fatal', r'coroner', 
    r'police', r'missing person', r'hit.and.run', r'suspect', r'manhunt', 
    r'lockdown', r'arrest', r'harassment', r'stalking', r'911', r'burglar',
    r'theft', r'steal', r'sexual abuse', r'cartel', r'crash', r'accident',
    r'charge', r'feds', r'trial', r'verdict', r'shoot', r'gun', r'emergency',
    r'assault', r'battery', r'robbery', r'dui'
]
PRIORITY_PATTERN = re.compile('|'.join(PRIORITY_KEYWORDS), re.IGNORECASE)

def load_sources(filepath="sources.json"):
    """Loads the JSON configuration of competitors."""
    with open(filepath, 'r') as file:
        return json.load(file)

def send_report_email(md_filepath):
    """Reads the generated markdown report and emails it directly in the body."""
    if not SEND_EMAIL or not TARGET_EMAIL:
        return
        
    print(f"\n📧 Routing report to {TARGET_EMAIL} for Teams pickup...", flush=True)

    try:
        # Read the raw Markdown text from the file
        with open(md_filepath, 'r', encoding='utf-8') as f:
            md_content = f.read()

        msg = MIMEMultipart()
        msg['From'] = SENDER_EMAIL
        msg['To'] = TARGET_EMAIL
        msg['Subject'] = "[MORNING-AGGREGATOR] Daily Update"

        # Inject the raw Markdown directly into the email body as plain text
        # This allows Power Automate to extract it cleanly for the Teams chat.
        msg.attach(MIMEText(md_content, 'plain', 'utf-8'))
            
        server = smtplib.SMTP(SMTP_SERVER, SMTP_PORT)
        server.starttls()
        server.login(SENDER_EMAIL, SENDER_PASSWORD)
        server.send_message(msg)
        server.quit()
        print(f"  -> Email successfully sent to the bridge.", flush=True)
    except Exception as e:
        print(f"  [!] Failed to send email alert: {e}", flush=True)

def main():
    print(f"=== Morning Sweep Aggregator Initiated [{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] ===", flush=True)
    
    try:
        config = load_sources()
        all_fetched_articles = []

        # 1. SCRAPING PHASE
        for source in config['competitors']:
            print("-" * 40, flush=True)
            articles = []
            
            if source['type'] == 'rss':
                articles = get_recent_articles(source['name'], source['url'], hours_back=16)
            elif source['type'] == 'json_feed':
                articles = get_proxy_headlines(source['name'], source['url'], hours_back=16)
            elif source['type'] == 'playwright':
                articles = scrape_with_playwright(source['name'], source['url'])
            else:
                print(f"[!] Unknown source type '{source['type']}' for {source['name']}.", flush=True)
                
            if articles:
                all_fetched_articles.extend(articles)
        
        print("-" * 40, flush=True)
        print(f"[*] Total articles fetched (before deduplication): {len(all_fetched_articles)}", flush=True)

        if not all_fetched_articles:
            print("[!] No new articles found across all sources.", flush=True)
            with open(MD_FILE, 'w', encoding='utf-8') as f:
                f.write(f"# 🌅 Morning Competitor Report\n**Generated:** {datetime.now().strftime('%Y-%m-%d %I:%M %p')}\n\n*No new articles found today.*")
            send_report_email(MD_FILE)
            return

        df_fetched = pd.DataFrame(all_fetched_articles)

        # 2. DEDUPLICATION PHASE
        if os.path.exists(CSV_FILE):
            df_existing = pd.read_csv(CSV_FILE, on_bad_lines='skip')
            df_new = df_fetched[~df_fetched['link'].isin(df_existing['link'])].copy()
        else:
            df_new = df_fetched.copy()

        # ==========================================================
        # 3. OVERNIGHT TIME WINDOW FILTERING PHASE
        # ==========================================================
        now = datetime.now()
        yesterday_5pm = (now - timedelta(days=1)).replace(hour=17, minute=0, second=0, microsecond=0)
        today_659am = now.replace(hour=6, minute=59, second=59, microsecond=999999)

        # Standardize strings to time objects and strip timezone offsets
        df_new['parsed_time'] = pd.to_datetime(df_new['published'], errors='coerce').dt.tz_localize(None)

        # Filter to overnight window only
        df_new = df_new[(df_new['parsed_time'] >= yesterday_5pm) & (df_new['parsed_time'] <= today_659am)]

        print(f"[*] Total truly new overnight articles to report: {len(df_new)}", flush=True)

        if df_new.empty:
            print("[*] No new overnight content found since the last run. Exiting.", flush=True)
            with open(MD_FILE, 'w', encoding='utf-8') as f:
                f.write(f"# 🌅 Morning Competitor Report\n**Generated:** {now.strftime('%Y-%m-%d %I:%M %p')}\n\n*No new articles published between 5:00 PM and 6:59 AM.*")
            send_report_email(MD_FILE)
            return

        # ==========================================================
        # 4. PRIORITY SORTING PHASE
        # ==========================================================
        df_new['is_priority'] = df_new['title'].astype(str).str.contains(PRIORITY_PATTERN) | df_new['link'].astype(str).str.contains(PRIORITY_PATTERN)
        
        df_priority = df_new[df_new['is_priority']]
        df_routine = df_new[~df_new['is_priority']]

        # ==========================================================
        # 5. REPORT GENERATION PHASE (Mimecast-Safe Formatting)
        # ==========================================================
        with open(MD_FILE, 'w', encoding='utf-8') as f:
            f.write("# 🌅 Morning Competitor Report\n")
            f.write(f"*Generated: {datetime.now().strftime('%Y-%m-%d %I:%M %p')}*\n\n")
            f.write("---\n\n")
            
            if not df_priority.empty:
                f.write("## 🚨 PRIORITY: CRIME & PUBLIC SAFETY\n\n")
                grouped_priority = df_priority.groupby('source')
                for source_name, group in grouped_priority:
                    f.write(f"### {source_name}\n\n")
                    for _, row in group.iterrows():
                        f.write(f"**{row['title']}**\n")
                        f.write(f"🔗 {row['link']}\n")
                        f.write(f"🕒 *Published: {row['published']}*\n\n")
                    f.write("---\n\n")
            
            if not df_routine.empty:
                f.write("## 📰 ROUTINE HEADLINES\n\n")
                grouped_routine = df_routine.groupby('source')
                for source_name, group in grouped_routine:
                    f.write(f"### {source_name}\n\n")
                    for _, row in group.iterrows():
                        f.write(f"**{row['title']}**\n")
                        f.write(f"🔗 {row['link']}\n")
                        f.write(f"🕒 *Published: {row['published']}*\n\n")
                    f.write("---\n\n")

        # ==========================================================
        # 6. DATABASE UPDATE PHASE
        # ==========================================================
        # We must drop the temporary tracking columns so they don't break the strict 4-column CSV schema
        df_new.drop(columns=['is_priority', 'parsed_time']).to_csv(CSV_FILE, mode='a', header=not os.path.exists(CSV_FILE), index=False)
        print(f"[+] CSV database updated with {len(df_new)} links.", flush=True)
        print(f"[+] Markdown report generated successfully at {MD_FILE}", flush=True)

        # ==========================================================
        # 7. FIRE EMAIL BROADCAST
        # ==========================================================
        send_report_email(MD_FILE)

    except KeyboardInterrupt:
        print("\n\n[!] Reporter canceled sweep via Ctrl+C. Exiting cleanly.", flush=True)
        return

if __name__ == "__main__":
    main()