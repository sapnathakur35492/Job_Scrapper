import csv
import json
import threading
from datetime import timedelta

from django.shortcuts import render, get_object_or_404
from django.http import JsonResponse, HttpResponse, StreamingHttpResponse
from django.core.paginator import Paginator
from django.db.models import Q, Count
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from core.models import Job

# ── Global sync state ──
_sync_state = {
    'running': False,
    'stop_requested': False,
    'last_sync': None,
    'last_scraped': 0,
    'last_saved': 0,
}


def dashboard(request):
    """Main dashboard with stats, source health, and recent jobs."""
    now = timezone.now()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    cutoff = now - timedelta(hours=24)
    
    total_jobs = Job.objects.filter(posted_date__gte=cutoff).count()
    published_jobs = Job.objects.filter(is_published=True, posted_date__gte=cutoff).count()
    reviewing_jobs = Job.objects.filter(is_reviewing=True, posted_date__gte=cutoff).count()
    archived_jobs = Job.objects.filter(is_archived=True, posted_date__gte=cutoff).count()
    visa_jobs = Job.objects.exclude(visa_type='').exclude(visa_type__isnull=True).filter(posted_date__gte=cutoff).count()
    today_jobs = Job.objects.filter(posted_date__gte=today_start).count()

    # Source breakdown - strictly last 24h
    sources = (
        Job.objects.filter(posted_date__gte=cutoff)
        .values('source')
        .annotate(count=Count('id'))
        .order_by('-count')
    )

    # Recent jobs - strictly last 24h
    recent_jobs = Job.objects.filter(posted_date__gte=cutoff).order_by('-posted_date')[:25]

    context = {
        'total_jobs': total_jobs,
        'published_jobs': published_jobs,
        'reviewing_jobs': reviewing_jobs,
        'archived_jobs': archived_jobs,
        'visa_jobs': visa_jobs,
        'today_jobs': today_jobs,
        'sources': sources,
        'recent_jobs': recent_jobs,
        'sync_running': _sync_state['running'],
        'last_sync': _sync_state['last_sync'],
    }
    return render(request, 'core/dashboard.html', context)


def job_list(request):
    """Searchable, filterable, paginated job listing."""
    cutoff = timezone.now() - timedelta(hours=24)
    jobs = Job.objects.filter(posted_date__gte=cutoff).order_by('-posted_date', '-created_at')

    # Search
    search_query = request.GET.get('q', '').strip()
    if search_query:
        jobs = jobs.filter(
            Q(title__icontains=search_query) |
            Q(company__icontains=search_query) |
            Q(skills__icontains=search_query) |
            Q(description__icontains=search_query)
        )

    # Filter by source
    source_filter = request.GET.get('source', '')
    if source_filter:
        jobs = jobs.filter(source=source_filter)

    # Filter by visa type
    visa_filter = request.GET.get('visa', '')
    if visa_filter:
        jobs = jobs.filter(visa_type__icontains=visa_filter)

    # Filter by status
    status_filter = request.GET.get('status', '')
    if status_filter == 'published':
        jobs = jobs.filter(is_published=True)
    elif status_filter == 'reviewing':
        jobs = jobs.filter(is_reviewing=True)
    elif status_filter == 'archived':
        jobs = jobs.filter(is_archived=True)

    # Available sources for filter dropdown
    available_sources = (
        Job.objects.values_list('source', flat=True)
        .distinct()
        .order_by('source')
    )

    paginator = Paginator(jobs, 20)
    page_number = request.GET.get('page', 1)
    page_obj = paginator.get_page(page_number)

    context = {
        'jobs': page_obj,
        'search_query': search_query,
        'source_filter': source_filter,
        'visa_filter': visa_filter,
        'status_filter': status_filter,
        'available_sources': available_sources,
        'sync_running': _sync_state['running'],
    }
    return render(request, 'core/job_list.html', context)


def job_detail(request, job_id):
    """Single job detail page."""
    job = get_object_or_404(Job, id=job_id)
    skills_list = [s.strip() for s in job.skills.split(',') if s.strip()] if job.skills else []

    context = {
        'job': job,
        'skills_list': skills_list,
        'sync_running': _sync_state['running'],
    }
    return render(request, 'core/job_detail.html', context)


@csrf_exempt
@require_POST
def api_trigger_sync(request):
    """API endpoint to trigger an auto-sync from the dashboard."""
    global _sync_state

    if _sync_state['running']:
        return JsonResponse({'status': 'busy', 'message': 'Sync already running'})

    def run_sync():
        global _sync_state
        _sync_state['running'] = True
        _sync_state['stop_requested'] = False
        import time
        try:
            from core.scrapers.engine import ScraperEngine
            while not _sync_state['stop_requested']:
                engine = ScraperEngine()
                engine.run_sync(stop_check=lambda: _sync_state['stop_requested'])
                
                if _sync_state['stop_requested']:
                    break
                    
                _sync_state['last_scraped'] = getattr(engine, '_last_scraped', 0)
                _sync_state['last_saved'] = getattr(engine, '_last_saved', 0)
                _sync_state['last_sync'] = timezone.now().strftime('%Y-%m-%d %H:%M:%S')
                
                # Small delay between continuous sync cycles
                for _ in range(60): # 60 seconds
                    if _sync_state['stop_requested']:
                        break
                    time.sleep(1)
                    
        except Exception as e:
            print(f"Sync error: {e}")
        finally:
            _sync_state['running'] = False
            _sync_state['stop_requested'] = False
            _sync_state['last_sync'] = timezone.now().strftime('%Y-%m-%d %H:%M:%S')

    thread = threading.Thread(target=run_sync, daemon=True)
    thread.start()

    return JsonResponse({
        'status': 'ok',
        'message': 'Auto-Sync started in background',
        'scraped': 0,
        'saved': 0,
    })


@csrf_exempt
@require_POST
def api_stop_sync(request):
    """API endpoint to gracefully stop the auto-sync."""
    global _sync_state
    
    if not _sync_state['running']:
        return JsonResponse({'status': 'ok', 'message': 'Sync is not running'})
        
    _sync_state['stop_requested'] = True
    return JsonResponse({'status': 'ok', 'message': 'Stop signal sent'})


def api_status(request):
    """Enriched API endpoint for sync status and real-time dashboard updates."""
    now = timezone.now()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    cutoff = now - timedelta(hours=24)
    
    recent_jobs_query = Job.objects.filter(posted_date__gte=cutoff).order_by('-posted_date')[:15]
    recent_jobs = []
    for j in recent_jobs_query:
        recent_jobs.append({
            'id': j.id,
            'title': j.title,
            'company': j.company,
            'company_logo': j.company_logo,
            'location': j.location,
            'source': j.source,
            'visa_type': j.visa_type,
            'posted_date': j.posted_date.strftime('%b %d, %Y') if j.posted_date else '—',
            'external_apply_link': j.external_apply_link,
            'url': f"/jobs/{j.id}/"
        })

    # Source tracking counts
    source_counts = list(Job.objects.filter(posted_date__gte=cutoff).values('source').annotate(count=Count('id')).order_by('-count'))

    return JsonResponse({
        'syncing': _sync_state['running'],
        'last_sync': _sync_state['last_sync'],
        'total_jobs': Job.objects.filter(posted_date__gte=cutoff).count(),
        'published_jobs': Job.objects.filter(is_published=True, posted_date__gte=cutoff).count(),
        'reviewing_jobs': Job.objects.filter(is_reviewing=True, posted_date__gte=cutoff).count(),
        'visa_jobs': Job.objects.exclude(visa_type='').exclude(visa_type__isnull=True).filter(posted_date__gte=cutoff).count(),
        'today_jobs': Job.objects.filter(posted_date__gte=today_start).count(),
        'archived_jobs': Job.objects.filter(is_archived=True, posted_date__gte=cutoff).count(),
        'recent_jobs': recent_jobs,
        'source_counts': source_counts,
    })


def export_csv(request):
    """Export all jobs as CSV in the exact required format."""
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = f'attachment; filename="sociax_jobs_{timezone.now().strftime("%Y%m%d_%H%M%S")}.csv"'

    writer = csv.writer(response)
    writer.writerow([
        'Job Title',
        'Company Name',
        'Company Logo URL',
        'Location',
        'Employment Type',
        'Experience',
        'Posted / Updated Date',
        'Salary',
        'Required Skills',
        'Full Job Description',
        'Direct Company Apply URL'
    ])

    cutoff = timezone.now() - timedelta(hours=24)
    jobs = Job.objects.filter(posted_date__gte=cutoff).order_by('-posted_date', '-created_at')
    
    # Apply dashboard filters to ensure 1:1 parity with UI
    search_query = request.GET.get('q', '').strip()
    if search_query:
        from django.db.models import Q
        jobs = jobs.filter(
            Q(title__icontains=search_query) |
            Q(company__icontains=search_query) |
            Q(skills__icontains=search_query) |
            Q(description__icontains=search_query)
        )

    source_filter = request.GET.get('source', '')
    if source_filter:
        jobs = jobs.filter(source=source_filter)

    visa_filter = request.GET.get('visa', '')
    if visa_filter:
        jobs = jobs.filter(visa_type__icontains=visa_filter)

    status_filter = request.GET.get('status', '')
    if status_filter == 'published':
        jobs = jobs.filter(is_published=True)
    elif status_filter == 'reviewing':
        jobs = jobs.filter(is_reviewing=True)
    elif status_filter == 'archived':
        jobs = jobs.filter(is_archived=True)

    for job in jobs:
        posted_date = job.posted_date.strftime('%Y-%m-%d') if job.posted_date else ''
        writer.writerow([
            job.title,
            job.company,
            job.company_logo,
            job.location,
            job.employment_type,
            job.experience_years,
            posted_date,
            job.salary_range,
            job.skills,
            job.description,
            job.external_apply_link,
        ])

    return response


@csrf_exempt
@require_POST
def delete_job(request, job_id):
    """Delete a single job by ID."""
    job = get_object_or_404(Job, id=job_id)
    job.delete()
    return JsonResponse({'status': 'ok'})


@csrf_exempt
@require_POST
def clear_all_jobs(request):
    """Delete all jobs from the database (All Clear)."""
    Job.objects.all().delete()
    return JsonResponse({'status': 'ok'})
