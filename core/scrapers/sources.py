"""
Sociax Sync — 3 Source Scrapers
Only: Simplify Jobs, Jobright.ai, MigrateMate
"""
import re
import json
import logging
import requests
import time
import random
import cloudscraper
import hashlib
from core.utils import (
    clean_text, is_visa_sponsored, is_entry_level,
    is_us_based, is_direct_link, generate_job_hash,
    clean_location, get_favicon_url, fetch_full_description,
    extract_job_metadata, resolve_apply_link, AGGREGATOR_DOMAINS
)
from datetime import datetime, timezone as tz
from bs4 import BeautifulSoup
from concurrent.futures import ThreadPoolExecutor, as_completed

log = logging.getLogger('sociax_sync')

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/118.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:109.0) Gecko/20100101 Firefox/119.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.1 Safari/605.1.15",
]

# Setup advanced scraping session
def create_stealth_scraper():
    return cloudscraper.create_scraper(
        browser={
            'browser': 'chrome',
            'platform': 'windows',
            'desktop': True
        }
    )

scraper = create_stealth_scraper()
scraper.headers.update({
    'Accept-Language': 'en-US,en;q=0.9',
    'Sec-Fetch-Dest': 'document',
    'Sec-Fetch-Mode': 'navigate',
    'Sec-Fetch-Site': 'none',
    'Sec-Fetch-User': '?1',
    'Upgrade-Insecure-Requests': '1',
    'DNT': '1',
})

# ═══════════════════════════════════════════════════════════
#  1. SIMPLIFY JOBS — GitHub JSON (listings.json)
# ═══════════════════════════════════════════════════════════
class SimplifyScraper:
    """
    Pulls from SimplifyJobs/New-Grad-Positions GitHub repo.
    The repo has a structured JSON file at:
    .github/scripts/listings.json
    Each entry has: title, company_name, url, locations[], sponsorship, 
    date_posted (unix timestamp), active, is_visible, category
    """
    REPOS = [
        ("SimplifyJobs", "Summer2026-Internships", "dev"),
        ("SimplifyJobs", "New-Grad-Positions", "dev"),
        ("SimplifyJobs", "Summer2025-Internships", "main"),
        ("SimplifyJobs", "Off-Campus-Positions", "main"),
    ]

    def fetch(self, query=None):
        jobs = []
        for org, repo, branch in self.REPOS:
            url = f"https://raw.githubusercontent.com/{org}/{repo}/refs/heads/{branch}/.github/scripts/listings.json"
            try:
                log.info(f"    📥 Fetching Simplify: {org}/{repo}")
                time.sleep(random.uniform(1.0, 2.0)) # Delay to prevent bot detection
                resp = scraper.get(url, timeout=30)
                if resp.status_code != 200:
                    log.warning(f"    ⚠️ Simplify {repo} returned {resp.status_code}")
                    continue

                data = json.loads(resp.text)
                log.info(f"    ← Simplify {repo}: {len(data)} total listings")

                for item in data:
                    # Only active and visible jobs
                    if not item.get('active', False):
                        continue

                    title = item.get('title', '').strip()
                    company = item.get('company_name', '').strip()
                    apply_url = item.get('url', '').strip()
                    locations = item.get('locations', [])
                    location_str = ', '.join(locations) if locations else 'USA'
                    sponsorship = item.get('sponsorship', '')
                    category = item.get('category', '')

                    # Parse unix timestamp
                    posted_ts = item.get('date_posted', 0)
                    try:
                        posted_date = datetime.fromtimestamp(posted_ts, tz=tz.utc)
                    except Exception:
                        posted_date = None

                    # Determine visa type from sponsorship field
                    visa_type = ''
                    if sponsorship and 'offers sponsorship' in sponsorship.lower():
                        visa_type = 'H-1B'

                    jobs.append({
                        'source': f'Simplify/{repo}',
                        'source_job_id': item.get('id', ''),
                        'title': title,
                        'company': company,
                        'location': location_str,
                        'description': f"{title} at {company}. Category: {category}. Sponsorship: {sponsorship}.",
                        'external_apply_link': apply_url,
                        'employment_type': 'Full-time',
                        'salary_range': '',
                        'company_logo': '',
                        'posted_date': posted_date,
                        'visa_type': visa_type,
                    })

            except Exception as e:
                log.error(f"    ❌ Simplify {repo} error: {e}")

        log.info(f"    ✅ Simplify total active: {len(jobs)}")
        return jobs

# ═══════════════════════════════════════════════════════════
#  2. JOBRIGHT.AI — GitHub Markdown Tables (README.md)
# ═══════════════════════════════════════════════════════════
class JobrightScraper:
    """
    Pulls from jobright-ai GitHub repos.
    Each repo has a README.md with markdown tables of jobs.
    Format: | Company | Job Title | Location | Apply Link | Date |
    """
    REPOS = [
        "Daily-H1B-Jobs-In-Tech",
        "2026-Software-Engineer-Internship",
        "2026-Data-Analysis-Internship",
        "2026-Engineer-Internship",
        "2026-Product-Management-Internship",
        "2026-Design-Internship",
        "2026-Business-Analyst-Internship",
        "2026-Marketing-Internship",
        "2026-Account-Internship",
        "2026-Sales-Internship",
        "2026-HR-Internship",
        "2026-Legal-Internship",
        "2026-Education-Internship",
        "2026-Support-Internship",
        "2026-Art-Internship",
        "2026-Management-Internship",
        "2026-Consultant-Internship",
        "2026-Public-Sector-Internship",
        "2026-Finance-Internship",
        "2026-Mechanical-Engineering-Internship",
        "2026-Data-Analysis-New-Grad",
        "2026-Engineering-New-Grad",
        "2026-Business-Analyst-New-Grad",
        "2026-Account-New-Grad",
        "2026-Design-New-Grad",
        "2026-Consultant-New-Grad",
        "2026-Support-New-Grad",
        "2026-Marketing-New-Grad",
        "2026-Education-New-Grad",
        "2026-HR-New-Grad",
        "2026-Legal-New-Grad",
        "2026-Art-New-Grad",
        "2026-Management-New-Grad",
        "2026-Finance-New-Grad",
        "2026-Others-New-Grad",
        "2026-Others-Internship",
        # 2025 Repos for extra volume
        "2025-Software-Engineer-Internship",
        "2025-Data-Analysis-Internship",
        "2025-Engineer-Internship",
        "2025-Product-Management-Internship",
        "2025-Design-Internship",
        "2025-Business-Analyst-Internship",
        "2025-Marketing-Internship",
        "2025-Data-Analysis-New-Grad",
        "2025-Engineering-New-Grad",
        "2025-Business-Analyst-New-Grad"
    ]

    def fetch(self, query=None):
        jobs = []
        log.info(f"    🚀 Fetching Jobright repos in parallel...")
        
        def fetch_repo(repo):
            try:
                for branch in ['main', 'master']:
                    url = f"https://raw.githubusercontent.com/jobright-ai/{repo}/{branch}/README.md"
                    resp = scraper.get(url, timeout=15)
                    if resp.status_code == 200:
                        parsed = self._parse_markdown_table(resp.text, repo)
                        return parsed
                return []
            except Exception as e:
                log.error(f"    ❌ Jobright {repo} error: {e}")
                return []

        priority_repos = [r for r in self.REPOS if 'Internship' not in r]
        other_repos = [r for r in self.REPOS if 'Internship' in r]
        
        with ThreadPoolExecutor(max_workers=10) as executor:
            future_to_repo = {executor.submit(fetch_repo, r): r for r in priority_repos + other_repos}
            for future in as_completed(future_to_repo):
                result = future.result()
                if result:
                    jobs.extend(result)
        
        log.info(f"    ✅ Jobright total: {len(jobs)}")
        return jobs

    def _parse_markdown_table(self, md_text, repo_name):
        """Parse markdown table rows into job dicts."""
        jobs = []
        lines = md_text.split('\n')
        headers = []

        for line in lines:
            if not line.strip().startswith('|'):
                continue

            cells = [c.strip() for c in line.split('|')[1:-1]]
            if len(cells) < 4:
                continue

            if not headers and any('company' in c.lower() or 'title' in c.lower() or 'role' in c.lower() for c in cells):
                headers = [c.lower() for c in cells]
                continue
                
            if '---' in line:
                continue

            if not headers:
                continue

            job_data = {}
            for i, cell in enumerate(cells):
                if i >= len(headers):
                    break
                header = headers[i]

                link_pattern = r'\[([^\]]*)\]\(([^)]*)\)'
                links = re.findall(link_pattern, cell)
                clean = re.sub(link_pattern, r'\1', cell).strip()
                clean = re.sub(r'<[^>]+>', '', clean).strip()
                clean = re.sub(r'\*\*(.*?)\*\*', r'\1', clean)
                clean = clean.replace('↳', '').replace('**', '').replace('[', '').replace(']', '').strip()

                if 'company' in header:
                    job_data['company'] = clean
                    # If company has a link and title doesn't yet, keep it as fallback
                    if links and not job_data.get('apply_link'):
                         job_data['apply_link'] = links[0][1]
                elif 'title' in header or 'role' in header:
                    job_data['title'] = clean
                    if links:
                        # TITLE LINK IS THE REAL APPLY LINK
                        job_data['apply_link'] = links[0][1]
                elif 'location' in header:
                    job_data['location'] = clean
                elif 'date' in header or 'posted' in header:
                    job_data['date_str'] = clean

                # Strategy for generic "Apply" or "Link" columns
                if ('apply' in header or 'link' in header) and not job_data.get('apply_link'):
                    if links:
                        job_data['apply_link'] = links[0][1]
                    else:
                        raw_urls = re.findall(r'https?://[^\s)\]]+', cell)
                        if raw_urls:
                            job_data['apply_link'] = raw_urls[0]

            company = job_data.get('company', '')
            title = job_data.get('title', '')
            location = job_data.get('location', '')
            apply_link = job_data.get('apply_link', '')
            date_str = job_data.get('date_str', '')

            if title and company:
                raw_id = f"jr-{company}-{title}-{location or 'usa'}".lower()
                stable_id = hashlib.md5(raw_id.encode()).hexdigest()[:12]

                jobs.append({
                    'source': f'Jobright/{repo_name}',
                    'source_job_id': f"jr-{stable_id}",
                    'title': title,
                    'company': company,
                    'location': location or 'USA',
                    'description': f"{title} at {company}. Source: Jobright.ai ({repo_name})",
                    'external_apply_link': apply_link or '',
                    'employment_type': 'Internship' if 'Internship' in repo_name else 'Full-time',
                    'salary_range': '',
                    'company_logo': '',
                    'posted_date': self._parse_date(date_str),
                    'visa_type': '',
                })

        return jobs

    def _parse_date(self, date_str):
        if not date_str:
            return None
        date_str = date_str.lower().strip()
        now = datetime.now(tz=tz.utc)
        
        # Handle relative dates
        if 'today' in date_str or 'just now' in date_str or 'hours ago' in date_str:
            return now
        if 'yesterday' in date_str or '1 day ago' in date_str:
            return now - timedelta(days=1)
        
        days_ago_match = re.search(r'(\d+)\s+days?\s+ago', date_str)
        if days_ago_match:
            days = int(days_ago_match.group(1))
            return now - timedelta(days=days)

        # Standard format like "Apr 24"
        try:
            current_year = now.year
            import dateutil.parser
            dt = dateutil.parser.parse(date_str)
            if dt.year == 1900: # Year missing
                dt = dt.replace(year=current_year)
            
            # If date is in the future, it likely belongs to last year
            if dt > now and (dt - now).days > 1:
                dt = dt.replace(year=current_year - 1)
                
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=tz.utc)
                
            # If it's the exact same calendar day as today, treat it as just posted
            if dt.date() == now.date():
                return now
            # If it's exactly yesterday, treat it as 12 hours ago to stay fresh
            elif dt.date() == (now - timedelta(days=1)).date():
                return now - timedelta(hours=12)
                
            return dt
        except Exception:
            return None

# ═══════════════════════════════════════════════════════════
#  3. REMOTEOK — JSON API
# ═══════════════════════════════════════════════════════════
# ═══════════════════════════════════════════════════════════
#  3. REMOTEOK — JSON API
# ═══════════════════════════════════════════════════════════
class RemoteOkScraper:
    """
    Scrapes remoteok.com API.
    """
    
    def fetch(self, query=None):
        jobs = []
        url = "https://remoteok.com/api"
        
        log.info(f"    📥 Fetching RemoteOK API...")
        try:
            ua = random.choice(USER_AGENTS)
            resp = scraper.get(url, timeout=20, headers={'User-Agent': ua})
            if resp.status_code == 200:
                data = resp.json()
                if len(data) > 1:
                    job_data = data[1:]
                    log.info(f"    ← RemoteOK: {len(job_data)} total listings")
                    
                    for item in job_data:
                        title = item.get('position', '').strip()
                        company = item.get('company', '').strip()
                        if not title or not company:
                            continue
                            
                        date_str = item.get('date', '')
                        posted_date = None
                        try:
                            if date_str:
                                import dateutil.parser
                                dt = dateutil.parser.parse(date_str)
                                if dt.tzinfo is None:
                                    dt = dt.replace(tzinfo=tz.utc)
                                posted_date = dt
                        except:
                            pass
                            
                        apply_url = item.get('apply_url') or item.get('url') or ''
                        location_raw = item.get('location', '')
                        
                        salary_min = item.get('salary_min')
                        salary_max = item.get('salary_max')
                        salary = ""
                        if salary_min and salary_max:
                            salary = f"${salary_min:,} - ${salary_max:,} /year"
                        
                        jobs.append({
                            'source': 'RemoteOK',
                            'source_job_id': f"ro-{item.get('id', '')}",
                            'title': title,
                            'company': company,
                            'location': location_raw if location_raw else 'Remote',
                            'description': item.get('description', '')[:500] + '... Source: RemoteOK',
                            'external_apply_link': apply_url,
                            'employment_type': 'Full-time',
                            'salary_range': salary,
                            'company_logo': item.get('company_logo', ''),
                            'posted_date': posted_date,
                            'visa_type': 'Visa' if 'visa' in title.lower() or 'sponsorship' in title.lower() else '',
                        })
            else:
                log.warning(f"    ⚠️ RemoteOK returned {resp.status_code}")
                
        except Exception as e:
            log.error(f"    ❌ RemoteOK error: {e}")

        return jobs
