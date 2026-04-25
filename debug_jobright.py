import cloudscraper
import re
import json

scraper = cloudscraper.create_scraper()
test_urls = [
    'https://jobright.ai/jobs/info/69eb90d20a6e095553047bca',
    'https://jobright.ai/jobs/info/69eb746e5356a60f4001c23a',
    'https://jobright.ai/jobs/info/69eb4464b67cec4f9b1b7074'
]

for url in test_urls:
    print(f"\n--- Testing: {url} ---")
    resp = scraper.get(url, timeout=15)
    
    # Check for direct redirects
    if resp.url != url:
        print(f"Redirected to: {resp.url}")
    
    # Check for ATS links in text
    ats_keywords = ['workday', 'greenhouse', 'lever', 'icims', 'smartrecruiters', 'ashby', 'bamboohr', 'boards.', 'careers.', 'apply.']
    urls = re.findall(r'https?://[^\s"\'<>\\]+', resp.text)
    for u in urls:
        if any(k in u.lower() for k in ats_keywords) and 'jobright.ai' not in u.lower():
            print(f"FOUND ATS: {u}")
            
    # Check for __NEXT_DATA__ or similar JSON blobs
    next_data_match = re.search(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', resp.text, re.DOTALL)
    if next_data_match:
        try:
            data = json.loads(next_data_match.group(1))
            # Search recursively for external URLs
            def find_urls(obj):
                if isinstance(obj, str):
                    if obj.startswith('http') and not any(x in obj for x in ['jobright.ai', 'google', 'facebook', 'linkedin']):
                        print(f"FOUND JSON URL: {obj}")
                elif isinstance(obj, dict):
                    for v in obj.values(): find_urls(v)
                elif isinstance(obj, list):
                    for v in obj: find_urls(v)
            
            find_urls(data)
        except: pass
