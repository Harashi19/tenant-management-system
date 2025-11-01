from celery import shared_task
from django.utils import timezone
from datetime import timedelta
from .models import Tenant, Application
from .emails import EmailManager


@shared_task
def send_payment_reminders():
    """Scheduled task to send payment reminders"""
    tenants = Tenant.objects.all()
    for tenant in tenants:
        EmailManager.send_payment_reminder(tenant)
    return f"Sent reminders to {tenants.count()} tenants"


@shared_task
def check_proof_deadlines():
    """Check and warn about approaching deadlines"""
    # Find applications with deadline in 3 days
    three_days = timezone.now() + timedelta(days=3)
    applications = Application.objects.filter(
        proof_deadline__lte=three_days,
        proof_deadline__gte=timezone.now(),
        proof_status='pending'
    )

    for app in applications:
        EmailManager.send_proof_deadline_warning(app)

    return f"Warned {applications.count()} users about deadlines"


@shared_task
def handle_missed_deadlines():
    """Handle applications with missed deadlines"""
    now = timezone.now()
    missed_apps = Application.objects.filter(
        proof_deadline__lt=now,
        proof_status='pending'
    )

    for app in missed_apps:
        app.unreserve_countdown = now + timedelta(hours=24)
        app.save()

    return f"Set countdown for {missed_apps.count()} missed deadlines"