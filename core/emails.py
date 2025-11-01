from django.core.mail import send_mail, EmailMultiAlternatives
from django.template.loader import render_to_string
from django.conf import settings
from django.utils import timezone
from datetime import timedelta
from .models import *
from django.conf import settings


class EmailManager:
    """Manages all email communications"""

    @staticmethod
    def send_application_approved(application):
        """Send email when application is approved"""
        subject = 'Your Application Has Been Approved'
        user_email = application.user.email

        context = {
            'username': application.user.username,
            'bed': f"{application.room.room.room_number}-{application.room.bed_number}",
            'deadline': application.proof_deadline.strftime('%Y-%m-%d'),
        }

        html_message = f"""
        <h2>Application Approved!</h2>
        <p>Hi {context['username']},</p>
        <p>Great news! Your application for bed {context['bed']} has been approved.</p>
        <p><strong>Next Step:</strong> Please upload proof of down payment by {context['deadline']}</p>
        <p><a href="{settings.SITE_URL}/dashboard/">View Dashboard</a></p>
        """

        send_mail(subject, f"Application approved for {context['bed']}",
                  settings.DEFAULT_FROM_EMAIL, [user_email], html_message=html_message)

    @staticmethod
    def send_application_rejected(application):
        """Send email when application is rejected"""
        subject = 'Application Status Update'
        user_email = application.user.email

        context = {
            'username': application.user.username,
            'bed': f"{application.room.room.room_number}-{application.room.bed_number}",
        }

        html_message = f"""
        <h2>Application Update</h2>
        <p>Hi {context['username']},</p>
        <p>Unfortunately, your application for bed {context['bed']} was not approved at this time.</p>
        <p>Please try applying for another available bed or contact support.</p>
        <p><a href="{settings.SITE_URL}/dashboard/">View Available Beds</a></p>
        """

        send_mail(subject, "Application rejected",
                  settings.DEFAULT_FROM_EMAIL, [user_email], html_message=html_message)

    @staticmethod
    def send_payment_reminder(tenant):
        """Send payment reminder to tenant"""
        subject = 'Rental Payment Reminder'
        user_email = tenant.user.email

        html_message = f"""
        <h2>Payment Reminder</h2>
        <p>Hi {tenant.user.username},</p>
        <p>This is a reminder that your monthly rent of ${tenant.monthly_rent} is due.</p>
        <p><strong>Room:</strong> {tenant.room.room.room_number if tenant.room else 'N/A'}</p>
        <p>Please upload your payment proof in the dashboard.</p>
        <p><a href="{settings.SITE_URL}/payments/">Pay Now</a></p>
        """

        send_mail(subject, f"Payment reminder: ${tenant.monthly_rent}",
                  settings.DEFAULT_FROM_EMAIL, [user_email], html_message=html_message)

    @staticmethod
    def send_proof_deadline_warning(application):
        """Send warning when deadline is near (3 days)"""
        subject = 'Proof Submission Deadline - Urgent'
        user_email = application.user.email

        days_left = (application.proof_deadline - timezone.now()).days

        html_message = f"""
        <h2>⚠️ Deadline Alert</h2>
        <p>Hi {application.user.username},</p>
        <p>You have only <strong>{days_left} days</strong> to submit your proof of payment.</p>
        <p>Deadline: {application.proof_deadline.strftime('%Y-%m-%d %H:%M')}</p>
        <p><a href="{settings.SITE_URL}/upload-proof/{application.id}/">Upload Proof Now</a></p>
        """

        send_mail(subject, "Urgent: Upload proof before deadline",
                  settings.DEFAULT_FROM_EMAIL, [user_email], html_message=html_message)

    @staticmethod
    def send_payment_approved(payment):
        """Send payment approval confirmation"""
        subject = 'Payment Approved'
        user_email = payment.tenant.user.email

        html_message = f"""
        <h2>✓ Payment Approved</h2>
        <p>Hi {payment.tenant.user.username},</p>
        <p>Your payment of ${payment.amount} for {payment.month.strftime('%B %Y')} has been approved.</p>
        <p>Thank you!</p>
        <p><a href="{settings.SITE_URL}/payments/">View Payments</a></p>
        """

        send_mail(subject, f"Payment approved for {payment.amount}",
                  settings.DEFAULT_FROM_EMAIL, [user_email], html_message=html_message)

    @staticmethod
    def send_maintenance_assigned(maintenance_request):
        """Send notification when maintenance is assigned"""
        subject = 'Maintenance Request Assigned'
        user_email = maintenance_request.tenant.user.email

        html_message = f"""
        <h2>Maintenance Update</h2>
        <p>Hi {maintenance_request.tenant.user.username},</p>
        <p>Your maintenance request '{maintenance_request.title}' has been assigned.</p>
        <p>Assigned to: {maintenance_request.assigned_to.get_full_name() if maintenance_request.assigned_to else 'Pending'}</p>
        <p><a href="{settings.SITE_URL}/maintenance/">Track Request</a></p>
        """

        send_mail(subject, f"Maintenance assigned: {maintenance_request.title}",
                  settings.DEFAULT_FROM_EMAIL, [user_email], html_message=html_message)