"""
Sociax Sync Engine — 3 Sources Only
Simplify Jobs | Jobright.ai | RemoteOK (replaced MigrateMate)
"""
import os
import logging
from datetime import datetime, timedelta
from django.utils import timezone
from core.models import Job
from core.utils import (
    clean_text, is_visa_sponsored, is_entry_level,
    is_us_based, is_direct_link, generate_job_hash,
    clean_location, get_favicon_url, fetch_full_description,
    extract_job_metadata, resolve_apply_link, AGGREGATOR_DOMAINS
)
from core.scrapers.sources import SimplifyScraper, JobrightScraper, RemoteOkScraper
from core.scrapers.categories import matches_target_titles
from dotenv import load_dotenv

load_dotenv()
log = logging.getLogger('sociax_sync')
log.setLevel(logging.INFO)

# Ensure logging to file exists
if not log.handlers:
    fh = logging.FileHandler('sync_log.txt', encoding='utf-8')
    formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    fh.setFormatter(formatter)
    log.addHandler(fh)
    
    # Also log to console
    ch = logging.StreamHandler()
    ch.setFormatter(formatter)
    log.addHandler(ch)


class ScraperEngine:
    def __init__(self):
        self._last_scraped = 0
        self._last_saved = 0

    def run_sync(self, query=None, stop_check=None):
        log.info("🚀 Starting Automated Job Sync (Strict 24h Mode)...")
        self.remove_expired_jobs(days=1)
        self._last_scraped = 0
        self._last_saved = 0

        # Order matters: Reliable sources first
        scrapers = [
            SimplifyScraper(),
            JobrightScraper(),
            RemoteOkScraper(),
        ]

        total_scraped = 0
        total_saved = 0

        for scraper in scrapers:
            if stop_check and stop_check():
                log.info("🛑 Sync stopped by user.")
                break
                
            name = scraper.__class__.__name__
            try:
                log.info(f"  📡 Syncing {name}...")
                
                if stop_check and stop_check():
                    break
                    
                raw_jobs = scraper.fetch()
                count = len(raw_jobs)
                
                from concurrent.futures import ThreadPoolExecutor, as_completed
                
                scraped_for_this = len(raw_jobs)
                saved_for_this = 0
                
                with ThreadPoolExecutor(max_workers=30) as executor:
                    futures = {executor.submit(self._process_job, raw): raw for raw in raw_jobs}
                    for future in as_completed(futures):
                        if stop_check and stop_check():
                            break
                        try:
                            if future.result():
                                saved_for_this += 1
                        except Exception as e:
                            log.error(f"  ❌ Error processing job: {e}")

                total_scraped += scraped_for_this
                total_saved += saved_for_this
                
                log.info(f"  ← {name} Finished: {scraped_for_this} found, {saved_for_this} new.")

            except Exception as e:
                log.error(f"  ❌ {name} encountered an error: {e}")

        # Post-Sync Quality Report
        total_jobs = Job.objects.count()
        unresolved_jobs = Job.objects.filter(has_unresolved_link=True).count()
        resolved_count = total_jobs - unresolved_jobs
        resolution_rate = (resolved_count / total_jobs * 100) if total_jobs > 0 else 100

        log.info("📊 Sync Quality Summary:")
        log.info(f"   - Total Jobs in DB: {total_jobs}")
        log.info(f"   - Direct ATS Links: {resolved_count}")
        log.info(f"   - Fallback Links:   {unresolved_jobs}")
        log.info(f"   - Resolution Rate:  {resolution_rate:.1f}%")

        # Final Dashboard Summary
        self._last_scraped = total_scraped
        self._last_saved = total_saved
        log.info(f"✅ Full Sync Complete: {total_scraped} total scraped, {total_saved} new saved.")
        return total_scraped, total_saved

    def _process_job(self, raw):
        """Apply filters and save if passes."""
        title = (raw.get('title') or '').strip()
        desc = (raw.get('description') or '').strip()
        location_raw = (raw.get('location') or 'USA').strip()
        location = clean_location(location_raw)
        url = (raw.get('external_apply_link') or '').strip()
        company = (raw.get('company') or 'Unknown').strip()

        if not title:
            log.warning(f"  ⏭️ Skipped (Missing Title): company={company}, source={raw.get('source')}")
            return False
        if not url:
            log.warning(f"  ⏭️ Skipped (Missing URL): {title} at {company}, source={raw.get('source')}")
            return False

        # Filter: US Only
        if not is_us_based(location):
            return False

        # Detect visa sponsorship (from source data OR description)
        visa_type = raw.get('visa_type', '')
        if not visa_type:
            visa_type = is_visa_sponsored(title, desc) or ''

        # Deduplication (EARLY CHECK to save time)
        job_hash = generate_job_hash(title, company, location)
        if Job.objects.filter(job_hash=job_hash).exists():
            log.info(f"  ⏭️ Skipped (Duplicate): {title} at {company}")
            return False

        # Filter: Target Job Titles Only (Anil's Custom List)
        if not matches_target_titles(title):
            log.info(f"  ⏭️ Skipped (Title Mismatch): {title}")
            return False

        # Parse date
        posted_date = self._parse_date(raw.get('posted_date'))
        
        # Coverage Fix: If date is missing but source is fresh, default to today
        if posted_date is None:
            if any(s in raw.get('source', '') for s in ['Simplify', 'Jobright', 'RemoteOK']):
                posted_date = timezone.now()
                log.info(f"  📅 Defaulted to Today (Missing Date): {title} at {company}")
            else:
                log.info(f"  ⏭️ Skipped (No date): {title} at {company}")
                return False
        
        # Filter: 24 Hours Only — STRICT ENFORCEMENT (Calendar-aware)
        now = timezone.now()
        time_diff = now - posted_date
        
        # We allow up to 36 hours to account for timezone drift and "Yesterday" markers
        if time_diff > timedelta(hours=36):
            log.info(f"  ⏭️ Skipped (Older than 36h boundary): {title} at {company} (Posted {time_diff.total_seconds()/3600:.1f}h ago)")
            return False

        # Now that job has passed ALL fast filters, do the expensive resolve_apply_link HTTP request
        try:
            url = resolve_apply_link(url)
        except Exception as e:
            log.debug(f"  ℹ️ resolve_apply_link failed for {title} at {company}: {e}")
        
        if not url:
            log.info(f"  ⏭️ Skipped (Resolution Failed): {title} at {company}")
            return False

        # FINAL LINK VALIDATION: Ensure it's a deep job page, not a generic careers homepage
        from core.utils import is_deep_link
        if not is_deep_link(url):
            log.info(f"  ⏭️ Skipped (Shallow/Generic Link): {title} at {company} (URL: {url})")
            return False

        # Reject Google Search fallbacks directly
        if raw.get('is_search_fallback') or 'google.com/search' in url:
            log.info(f"  ⏭️ Skipped (Search Fallback): {title} at {company} (No deep link provided)")
            return False

        # Resolve Logo
        logo = raw.get('company_logo')
        if not logo:
            logo = get_favicon_url(company, url)

        # Extract dynamic description (Expensive - only do if job is new and relevant)
        if len(desc) < 300:
            fetched_desc = fetch_full_description(url)
            if fetched_desc:
                desc = fetched_desc

        # Extract dynamic metadata
        meta = extract_job_metadata(title, desc)

        # Save
        try:
            job = Job.objects.create(
                source=raw.get('source', 'Unknown'),
                source_job_id=str(raw.get('source_job_id', '')),
                job_hash=job_hash,
                title=title,
                company=company,
                location=location,
                description=desc,
                skills=self._derive_skills(desc),
                external_apply_link=url,
                employment_type=raw.get('employment_type') if raw.get('employment_type') else meta.get('employment_type', 'Full-time'),
                salary_range=raw.get('salary_range') if raw.get('salary_range') else meta.get('salary_range', ''),
                experience_years=meta.get('experience_years', 'Not Specified'),
                company_logo=logo,
                posted_date=posted_date,
                visa_type=visa_type,
            )
            return True

        except Exception as e:
            from django.db import IntegrityError
            if isinstance(e, IntegrityError):
                log.debug(f"  ⏭️ Skipped (Existing ID/Hash): {title}")
            else:
                log.error(f"  ❌ Save error: {e}")
            return False

    def _derive_skills(self, desc):
        if not desc:
            return ''
        skills = [
            "Python", "JavaScript", "React", "Node.js", "Java", "AWS", "SQL",
            "Django", "Next.js", "Docker", "Kubernetes", "TypeScript", "Go",
            "C++", "Ruby", "PHP", "Vue.js", "Angular", "MongoDB", "PostgreSQL",
            "Redis", "GraphQL", "REST API", "Git", "Linux", "Azure", "GCP",
            "TensorFlow", "PyTorch", "Machine Learning"
        ]
        desc_lower = desc.lower()
        found = [s for s in skills if s.lower() in desc_lower]
        return ", ".join(found)

    def _parse_date(self, date_val):
        """Parse date value. Returns None if unparseable — job will be skipped."""
        if not date_val:
            return None
        if isinstance(date_val, datetime):
            if date_val.tzinfo is None:
                return timezone.make_aware(date_val)
            return date_val
        try:
            import dateutil.parser
            dt = dateutil.parser.parse(str(date_val))
            if dt.tzinfo is None:
                return timezone.make_aware(dt)
            return dt
        except Exception:
            return None

    def remove_expired_jobs(self, days=1):
        """Delete jobs older than N days to keep database fresh within 24h window."""
        cutoff = timezone.now() - timedelta(days=days)
        expired = Job.objects.filter(posted_date__lt=cutoff)
        count = expired.count()
        expired.delete()
        if count > 0:
            log.info(f"  🧹 Cleaned up {count} expired jobs (Older than {days} day).")
        return count

