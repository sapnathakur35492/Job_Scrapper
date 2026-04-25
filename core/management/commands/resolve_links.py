import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urlparse

from django.core.management.base import BaseCommand
from django.db import models

from core.models import Job
from core.utils import resolve_apply_link, AGGREGATOR_DOMAINS

log = logging.getLogger('sociax_sync')

class Command(BaseCommand):
    help = 'Resolves aggregator URLs to direct company career page URLs for existing jobs.'

    def handle(self, *args, **options):
        # Find jobs that have unresolved link flag, OR contain an aggregator domain
        q_objects = models.Q(has_unresolved_link=True)
        for domain in AGGREGATOR_DOMAINS:
            q_objects |= models.Q(external_apply_link__icontains=domain)

        jobs_to_resolve = list(Job.objects.filter(q_objects))
        total = len(jobs_to_resolve)

        self.stdout.write(self.style.SUCCESS(f"Found {total} jobs to resolve."))

        if total == 0:
            return

        def process_job(job):
            try:
                original_url = job.external_apply_link
                resolved_url = resolve_apply_link(original_url)

                if resolved_url and resolved_url != original_url:
                    domain = urlparse(resolved_url).netloc.lower()
                    has_unresolved = any(agg in domain for agg in AGGREGATOR_DOMAINS)
                    
                    job.external_apply_link = resolved_url
                    job.has_unresolved_link = has_unresolved
                    job.save(update_fields=['external_apply_link', 'has_unresolved_link'])
                    return True, job.id, "Resolved" if not has_unresolved else "Still Unresolved"
                
                # Check if it's still unresolved even if it didn't change
                domain = urlparse(original_url).netloc.lower()
                if any(agg in domain for agg in AGGREGATOR_DOMAINS) and not job.has_unresolved_link:
                     job.has_unresolved_link = True
                     job.save(update_fields=['has_unresolved_link'])

                return False, job.id, "No Change"
            except Exception as e:
                return False, job.id, str(e)

        success_count = 0
        failed_count = 0

        # Process in parallel
        with ThreadPoolExecutor(max_workers=10) as executor:
            future_to_job = {executor.submit(process_job, job): job for job in jobs_to_resolve}
            for future in as_completed(future_to_job):
                updated, job_id, msg = future.result()
                if updated and msg == "Resolved":
                    success_count += 1
                else:
                    failed_count += 1
                
                if (success_count + failed_count) % 10 == 0:
                    self.stdout.write(f"Processed {success_count + failed_count}/{total}...")

        self.stdout.write(self.style.SUCCESS(f"Finished resolving. {success_count} fully resolved, {failed_count} unresolved/failed."))
