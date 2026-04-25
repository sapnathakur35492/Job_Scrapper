import re
import hashlib
from datetime import datetime
from urllib.parse import urlparse
import cloudscraper
import time
import random
from bs4 import BeautifulSoup
import json
import logging

log = logging.getLogger('sociax_sync')

scraper = cloudscraper.create_scraper(
    browser={
        'browser': 'chrome',
        'platform': 'windows',
        'desktop': True
    }
)
scraper.headers.update({
    'Accept-Language': 'en-US,en;q=0.9',
    'Sec-Fetch-Dest': 'document',
    'Sec-Fetch-Mode': 'navigate',
    'Sec-Fetch-Site': 'none',
    'Sec-Fetch-User': '?1',
    'Upgrade-Insecure-Requests': '1',
    'DNT': '1',
})

def clean_text(text):
    if not text:
        return ""
    # Remove HTML tags
    text = re.sub(r'<[^>]*>', ' ', text)
    # Remove extra whitespace
    return ' '.join(text.split())

def is_visa_sponsored(title, description):
    visa_keywords = [
        r'h-?1b', r'opt', r'cpt', r'tn visa', r'green card', r'j-?1', 
        r'visa sponsorship', r'sponsorship available', r'sponsorship provided',
        r'sponsorship is available'
    ]
    content = (title + " " + description).lower()
    found = []
    for kw in visa_keywords:
        if re.search(kw, content):
            found.append(kw.replace(r'?', ''))
    return ", ".join(set(found)) if found else None

def is_entry_level(title, description):
    entry_keywords = [
        r'junior', r'associate', r'entry[ -]level', r'new grad', r'intern', r'apprentice',
        r'0-?1 year', r'1-?2 years', r'0-?3 years', r'0-?5 years', r'years of experience:? [0-5]'
    ]
    exclude_keywords = [
        r'senior', r'lead', r'staff', r'principal', r'vp', r'director', r'manager', r'head of'
    ]
    
    title_lower = title.lower()
    description_lower = description.lower()
    
    # Check for entry level keywords in title or description
    is_entry = False
    for kw in entry_keywords:
        if re.search(kw, title_lower) or re.search(kw, description_lower):
            is_entry = True
            break
            
    # Check for exclusions in title (exclusions in description are tricky as they might list requirements for others)
    for kw in exclude_keywords:
        if re.search(kw, title_lower):
            # Special case: "Junior Product Manager" might be okay, but "Senior" is not.
            if "junior" not in title_lower:
                return False
                
    return is_entry

def clean_location(location):
    if not location:
        return "Remote / Unknown"
    
    # Remove things like `#5997` or `Corp`
    loc = re.sub(r'#\d+', '', location)
    loc = re.sub(r'\bCorp\b', '', loc, flags=re.IGNORECASE)
    
    # If it is US-FL-Orlando pattern
    m = re.search(r'US-([A-Z]{2})-(.*)', loc, re.IGNORECASE)
    if m:
        loc = f"{m.group(2).replace('-', ' ').title()}, {m.group(1).upper()}"
        
    loc = ' '.join(loc.split()).strip(', ')
    return loc

def get_favicon_url(company_name, apply_url=''):
    """Get a high-res favicon URL from the company website or generic domain."""
    domain = ""
    # List of common ATS domains to ignore for favicon checking
    ats_domains = [
        'greenhouse.io', 'lever.co', 'workday.com', 'myworkdayjobs.com',
        'ashbyhq.com', 'icims.com', 'taleo.net', 'bamboohr.com', 'smartrecruiters.com',
        'jobright.ai', 'simplify.jobs', 'migratemate.co'
    ]
    
    if apply_url:
        try:
            netloc = urlparse(apply_url).netloc.lower()
            if netloc.startswith('www.'):
                netloc = netloc[4:]
            
            is_ats = any(ats in netloc for ats in ats_domains)
            if not is_ats and netloc:
                domain = netloc
        except Exception:
            pass
            
    if not domain:
        # Fallback: synthesize a .com domain from the company name
        clean_name = re.sub(r'[^a-zA-Z0-9]', '', str(company_name)).lower()
        if clean_name:
            domain = f"{clean_name}.com"
        else:
            domain = "example.com"
            
    return f"https://www.google.com/s2/favicons?domain={domain}&sz=128"

def is_us_based(location):
    if not location:
        return True
    
    loc_lower = location.lower()
    
    # Priority check: If it explicitly mentions USA/US, it is US-based even if other countries mentioned
    if re.search(r'\b(usa?|united states)\b', loc_lower):
        return True

    blocked_patterns = {
        'australia': r'\baustralia\b', 'uk': r'\buk\b', 'united kingdom': r'\bunited kingdom\b',
        'india': r'\bindia\b', 'canada': r'\bcanada\b', 'germany': r'\bgermany\b',
        'france': r'\bfrance\b', 'europe': r'\beurope\b', 'asia': r'\basia\b',
        'brazil': r'\bbrazil\b', 'mexico': r'\bmexico\b', 'china': r'\bchina\b',
        'japan': r'\bjapan\b', 'spain': r'\bspain\b', 'italy': r'\bitaly\b'
    }
    
    for b, pattern in blocked_patterns.items():
        if re.search(pattern, loc_lower):
            # Special case: allow if it explicitly says "Remote (US)" or similar (redundant now but safe)
            if 'remote' in loc_lower and ('us' in loc_lower or 'usa' in loc_lower):
                continue
            return False
 
    us_keywords = [
        'usa', 'united states', 'us', 'remote', 'san francisco', 'new york', 'austin', 
        'seattle', 'chicago', 'boston', 'wa', 'ca', 'ny', 'tx', 'fl'
    ]
    # Check for US state codes (e.g., CA, NY, TX)
    state_codes = r'\b(AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY)\b'
    
    if any(kw in loc_lower for kw in us_keywords):
        return True
    if re.search(state_codes, location.upper()):
        return True
    return True
 
def is_direct_link(url):
    blocked_domains = ['linkedin.com', 'glassdoor.com', 'indeed.com', 'ziprecruiter.com', 'monster.com']
    for domain in blocked_domains:
        if domain in url.lower():
            return False
    return True
 
def is_deep_link(url):
    """Checks if a URL is likely a deep link to a specific job posting rather than a homepage."""
    if not url: return False
    url_lower = url.lower().rstrip('/')
    
    # Reject known aggregator/social domains that are not direct ATS
    # Users should NEVER land on these aggregator pages from our dashboard
    aggregators = [
        'linkedin.com', 'glassdoor.com', 'indeed.com', 'ziprecruiter.com',
        'jobright.ai', 'simplify.jobs', 'migratemate.co', 'remoteok.com'
    ]
    if any(d in url_lower for d in aggregators):
        return False

    parsed = urlparse(url_lower)
    path = parsed.path
    netloc = parsed.netloc

    # Automatically trust known ATS domains if they have at least *some* path
    ats_domains = [
        'greenhouse.io', 'lever.co', 'workday.com', 'myworkdayjobs.com',
        'ashbyhq.com', 'icims.com', 'taleo.net', 'bamboohr.com', 'smartrecruiters.com',
        'remoteok.com'
    ]
    if any(ats in netloc for ats in ats_domains) and len(path) > 1:
        return True
    
    # 0. Trust known careers/jobs subdomains automatically
    subdomain_trust = ['careers.', 'jobs.', 'apply.', 'career.', 'recruiting.']
    if any(s in netloc for s in subdomain_trust) and len(path) > 1:
        return True
        
    # 1. Homepage check: if path is empty or just '/', it's a homepage
    if not path or path == '/':
        return False
        
    # 2. Exclude common aggregator/careers homepages or company profiles
    shallow_paths = [
        '/jobs', '/careers', '/all-jobs', '/search-jobs', '/company', 
        '/school', '/about', '/openings', '/positions', '/work-with-us',
        '/careers/jobs', '/jobs/search', '/en-us/jobs', '/en-us/careers'
    ]
    path_clean = path.rstrip('/')
    if path_clean in shallow_paths:
        # If it's a known careers subdomain, we trust it even if shallow
        if any(s in netloc for s in subdomain_trust):
            return True
        return False

    # 3. Check for job markers in path (most reliable for deep links)
    job_markers = [
        '/job/', '/jobs/', '/posting/', '/requisition/', '/detail/', 
        '/apply/', '/careers/', '/vacancy/', '/p/', '/j/', '/o/', '/position/',
        '/l/', '/job-details/', '/opportunity/'
    ]
    has_marker = any(m in path for m in job_markers)
    
    # 4. Check for query parameters often found in job IDs
    has_query_id = any(k in parsed.query for k in ['jobId', 'job_id', 'gh_jid', 'requisition', 'postingId', 'id', 'pId', 'req', 'j'])

    # 5. Length and pattern heuristic (relaxed)
    has_slug = len(path) > 10 and (re.search(r'\d', path) or path.count('/') >= 2 or '-' in path)
    
    if has_marker or has_query_id or has_slug:
        # Final safety: exclude obvious search result pages
        if any(kw in path_clean for kw in ['search-results', 'job-search', '/all-']):
            return False
        return True
        
    return False

def generate_job_hash(title, company, location):
    """
    Generate a stable, unique hash for a job posting.
    Aggressive normalization to ensure 100% cross-source deduplication.
    """
    # 1. Normalize Title: Remove junk, abbreviations, and filler
    t = title.lower()
    t = re.sub(r'\(.*?\)|\[.*?\]', '', t) 
    t = re.sub(r'\b(remote|full-time|contract|hybrid|internship|intern|part-time|co-op)\b', '', t)
    t = re.sub(r'\b\d+\+?\s*(years?|yrs?|exp)\b', '', t)
    
    # Standardize common abbreviations
    t = re.sub(r'\bswe\b', 'software engineer', t)
    t = re.sub(r'\bdev\b', 'developer', t)
    t = re.sub(r'\beng\b', 'engineer', t)
    t = re.sub(r'\bmgr\b', 'manager', t)
    t = re.sub(r'\bsr\.?\b', 'senior', t)
    t = re.sub(r'\bjr\.?\b', 'junior', t)
    
    t = re.sub(r'[^a-zA-Z0-9]', ' ', t)
    t = ' '.join(t.split())
    
    # 2. Normalize Company: Remove legal suffixes and "The "
    c = company.lower()
    if c.startswith('the '): c = c[4:]
    c = re.sub(r'\b(inc|llc|corp|ltd|co|limited|corporation|incorporated|group|pvt|private|sa|ag|solutions|systems|technologies|tech)\.?\b', '', c)
    c = re.sub(r'[^a-zA-Z0-9]', ' ', c)
    c = ' '.join(c.split())
    
    # 3. Normalize Location: City level normalization
    l = (location or 'USA').lower().replace('usa', '').replace('united states', '').replace(', us', '')
    l = l.split(',')[0].strip()
    l = re.sub(r'[^a-zA-Z0-9]', ' ', l)
    l = ' '.join(l.split())
    
    data = f"{t}|{c}|{l}"
    return hashlib.md5(data.encode()).hexdigest()

def extract_job_metadata(title, desc):
    metadata = {}
    combined = f"{title}\n{desc}".lower()

    # 1. Employment Type
    if re.search(r'\b(intern|internship|co-op)\b', combined):
        metadata['employment_type'] = 'Internship'
    elif re.search(r'\bpart[- ]time\b', combined):
        metadata['employment_type'] = 'Part-time'
    elif re.search(r'\b(contract|contractor|freelance|temp)\b', combined):
        metadata['employment_type'] = 'Contract'
    else:
        metadata['employment_type'] = 'Full-time'

    # 2. Experience Years
    exp_matches = re.finditer(r'(\d+)\s*(?:-|to)\s*(\d+)\s*\+?\s*years?(?:\s+of\s+experience)?|\b(\d+)\+?\s*years?(?:\s+of\s+experience)?', combined)
    found_years = []
    for match in exp_matches:
        if match.group(1) and match.group(2):
            found_years.append(int(match.group(1)))
            found_years.append(int(match.group(2)))
        elif match.group(3):
            found_years.append(int(match.group(3)))

    valid_years = [y for y in found_years if y < 20] # Sanity check to avoid matching years like 2026
    
    if valid_years:
        min_yr = min(valid_years)
        max_yr = max(valid_years)
        if min_yr == max_yr:
            if min_yr == 0:
                metadata['experience_years'] = 'Entry Level'
            else:
                metadata['experience_years'] = f"{min_yr}+ years"
        elif max_yr - min_yr <= 7:
            metadata['experience_years'] = f"{min_yr}-{max_yr} years"
        else:
            metadata['experience_years'] = f"{min_yr}+ years"
    else:
        if is_entry_level(title, desc):
            metadata['experience_years'] = 'Entry Level'
        else:
            metadata['experience_years'] = 'Not Specified'

    # 3. Salary Range
    salary_regexes = [
        # $100,000 to $150,000 /yr
        r'\$[\d,]+\s*(?:-|to)\s*\$[\d,]+\s*(?:/yr|/year|per year|annually)?',
        # $100k - $150k
        r'\$[\d,]+[kK]?\s*(?:-|to)\s*\$[\d,]+[kK]?',
        # $50 - $80 /hr
        r'\$[\d.]+\s*(?:-|to)\s*\$[\d.]+\s*(?:/hr|/hour|per hour|an hour|/h)'
    ]
    salary = ""
    for regex in salary_regexes:
        match = re.search(regex, desc, re.IGNORECASE)
        if match:
            salary = match.group(0).strip()
            # Clean up the format
            salary = re.sub(r'(?i)\s*(/yr|/year|per year|annually)\s*', ' /yr', salary)
            salary = re.sub(r'(?i)\s*(/hr|/hour|per hour|an hour|/h)\s*', ' /hr', salary)
            break
            
    # Try one more specifically for UK/Europe formats if no $
    if not salary:
        match = re.search(r'£[\d,]+[kK]?\s*(?:-|to)\s*£[\d,]+[kK]?', desc, re.IGNORECASE)
        if match:
            salary = match.group(0).strip()
            
    if salary:
        metadata['salary_range'] = salary
    else:
        metadata['salary_range'] = 'Not Specified'

    return metadata

def fetch_full_description(url):
    """
    Dynamically fetch the full job description from the actual job posting URL.
    This parses JSON-LD JobPosting schema natively generated by modern ATS systems 
    (Greenhouse, Workday, Lever, etc.) to get data independent of complex UI loads.
    If schema falls back, attempts heuristic HTML parsing.
    """
    try:
        # Dynamic delay so we aren't blocked when fetching hundreds of missing descriptions
        time.sleep(random.uniform(1.0, 2.5))
        resp = scraper.get(url, timeout=20)
        if resp.status_code != 200:
            return ""

        soup = BeautifulSoup(resp.text, 'html.parser')

        # 1. Look for Standard JSON-LD JobPosting Schema (Highly Reliable)
        schemas = soup.find_all('script', type='application/ld+json')
        for schema_tag in schemas:
            try:
                data = json.loads(schema_tag.string)
                # Some sites wrap multiple schemas in a list
                if isinstance(data, list):
                    for item in data:
                        if isinstance(item, dict) and item.get('@type') == 'JobPosting' and item.get('description'):
                            return clean_text(item['description'])
                elif isinstance(data, dict) and data.get('@type') == 'JobPosting' and data.get('description'):
                    return clean_text(data['description'])
            except:
                continue

        # 2. Heuristic HTML Extraction Fallback
        for el in soup(['script', 'style', 'nav', 'header', 'footer', 'aside', 'form', 'noscript']):
            el.decompose()

        target_classes = ['job-description', 'description', 'posting-desc', 'job-details', 'jobDetails', 'job-info', 'show-more-less-html__markup', 'app-job-description']
        target_ids = ['job-description', 'description', 'job-details', 'content']

        desc_container = None
        for class_name in target_classes:
            desc_container = soup.find(class_=re.compile(class_name, re.I))
            if desc_container: break

        if not desc_container:
            for id_name in target_ids:
                desc_container = soup.find(id=re.compile(id_name, re.I))
                if desc_container: break

        if desc_container:
            return clean_text(desc_container.get_text(separator=' ', strip=True))

        return ""
    except Exception as e:
        return ""

# ─────────────────────────────────────────────────────────────────
#  Aggregator link resolver — extracts real company apply URL
# ─────────────────────────────────────────────────────────────────

def clean_redirect_url(url):
    """Extract final URL if wrapped in a tracking/redirect parameter."""
    if not url: return url
    try:
        from urllib.parse import urlparse, parse_qs
        parsed = urlparse(url)
        query = parse_qs(parsed.query)
        for key in ['url', 'redirect', 'target', 'link', 'href', 'ru']:
            if key in query and query[key][0].startswith('http'):
                return query[key][0]
    except Exception:
        pass
    return url

AGGREGATOR_DOMAINS = ['jobright.ai', 'migratemate.co', 'simplify.jobs', 'remoteok.com']

def resolve_apply_link(url):
    """
    If `url` points to a known aggregator (Jobright, MigrateMate, Simplify), fetch the
    job detail page and extract the real company/ATS apply link.
    """
    if not url:
        return url

    try:
        parsed = urlparse(url)
        netloc = parsed.netloc.lower()
        if netloc.startswith('www.'):
            netloc = netloc[4:]
    except Exception:
        return url

    # Only attempt resolution for known aggregators
    is_aggregator = any(agg in netloc for agg in AGGREGATOR_DOMAINS)
    if not is_aggregator:
        return url if is_deep_link(url) else None

    try:
        # Use cloudscraper to bypass protections
        time.sleep(random.uniform(0.5, 1.5))
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'}
        resp = scraper.get(url, timeout=15, allow_redirects=True, headers=headers)
        
        # If we redirected to a DIFFERENT domain that is NOT an aggregator, trust it!
        final_url = resp.url
        final_netloc = urlparse(final_url).netloc.lower().lstrip('www.')
        if not any(agg in final_netloc for agg in AGGREGATOR_DOMAINS):
            if is_deep_link(final_url):
                return final_url

        if resp.status_code != 200:
            return url if not is_aggregator else None

        soup = BeautifulSoup(resp.text, 'html.parser')
        
        # Check for broken page markers
        page_text = soup.get_text().lower()
        broken_markers = ["wrong turn", "page not found", "404", "this page doesn't exist", "link expired", "job no longer available"]
        if any(marker in page_text for marker in broken_markers):
            return None 

        # Strategy 3: Look for "Apply" buttons or links
        apply_selectors = [
            'a[href*="apply"]', 'a.apply', 'button.apply',
            'a[href*="lever.co"]', 'a[href*="greenhouse.io"]', 'a[href*="workday"]'
        ]
        
        ats_hints = [
            'greenhouse.io', 'lever.co', 'workday.com', 'myworkdayjobs.com',
            'ashbyhq.com', 'icims.com', 'taleo.net', 'bamboohr.com',
            'smartrecruiters.com', 'jobs.', 'careers.', 'apply.',
        ]

        for selector in apply_selectors:
            for tag in soup.select(selector):
                href = tag.get('href')
                if not href or not href.startswith('http'): continue
                href = clean_redirect_url(href)
                link_domain = urlparse(href).netloc.lower().lstrip('www.')
                if not any(agg in link_domain for agg in AGGREGATOR_DOMAINS):
                    if any(hint in link_domain for hint in ats_hints):
                        return href

        # Strategy 4: JSON-LD JobPosting
        for script in soup.find_all('script', type='application/ld+json'):
            try:
                data = json.loads(script.string)
                if isinstance(data, list):
                    for d in data:
                        if isinstance(d, dict) and d.get('@type') == 'JobPosting':
                            apply_url = d.get('url') or d.get('applyUrl', '')
                            if apply_url and apply_url.startswith('http'):
                                apply_url = clean_redirect_url(apply_url)
                                link_domain = urlparse(apply_url).netloc.lower().lstrip('www.')
                                if not any(agg in link_domain for agg in AGGREGATOR_DOMAINS):
                                    return apply_url
                elif isinstance(data, dict) and data.get('@type') == 'JobPosting':
                    apply_url = data.get('url') or data.get('applyUrl', '')
                    if apply_url and apply_url.startswith('http'):
                        apply_url = clean_redirect_url(apply_url)
                        link_domain = urlparse(apply_url).netloc.lower().lstrip('www.')
                        if not any(agg in link_domain for agg in AGGREGATOR_DOMAINS):
                            return apply_url
            except: continue

        # Strategy 6: Aggressive Next.js __NEXT_DATA__ search for Jobright/Simplify
        next_data = soup.find('script', id='__NEXT_DATA__')
        if next_data and next_data.string:
            try:
                # Find all URLs in the JSON blob
                raw_urls = re.findall(r'https?://[^\s"\'<>\\]+', next_data.string)
                for found_url in raw_urls:
                    found_url = clean_redirect_url(found_url)
                    link_domain = urlparse(found_url).netloc.lower().lstrip('www.')
                    if not any(agg in link_domain for agg in AGGREGATOR_DOMAINS):
                        if any(hint in link_domain for hint in ats_hints):
                            return found_url
            except: pass

    except Exception as e:
        log.error(f"Error in resolve_apply_link: {str(e)}")
        pass  # Graceful fallback — never crash the sync pipeline
    
    # Coverage Fallback: If we couldn't resolve a new link, but the original URL is ALREADY a valid deep link, keep it!
    # This prevents dropping jobs from sources that might be blocking our scraper but provided valid links.
    if is_deep_link(url):
        return url
        
    log.warning(f"  ❌ Failed to resolve aggregator link: {url}")
    return None
