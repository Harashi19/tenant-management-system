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

    @staticmethod
    def send_checkin_approved(checkin_request):
        """Send email when check-in is approved"""
        subject = '✅ Check-in Approved - Welcome!'
        user_email = checkin_request.tenant.user.email

        html_message = f"""
           <h2>🏠 Welcome to {checkin_request.room.room_number}!</h2>
           <p>Hi {checkin_request.tenant.user.get_full_name()},</p>
           <p>Great news! Your check-in request has been approved.</p>

           <div style="background: #f0f8ff; padding: 20px; border-radius: 8px; margin: 20px 0;">
               <h3>Check-in Details:</h3>
               <p><strong>Room:</strong> {checkin_request.room.room_number}</p>
               <p><strong>Check-in Date:</strong> {checkin_request.actual_checkin_date.strftime('%B %d, %Y')}</p>
               <p><strong>Monthly Rent:</strong> ${checkin_request.tenant.monthly_rent}</p>
           </div>

           <div style="background: #fff3cd; padding: 15px; border-radius: 8px; margin: 20px 0;">
               <h4>📋 Important Reminders:</h4>
               <ul>
                   <li>Your first rent payment for {checkin_request.actual_checkin_date.strftime('%B %Y')} is now due</li>
                   <li>Please upload your payment proof in the dashboard</li>
                   <li>Future payments will be tracked automatically each month</li>
                   <li>Keep your receipts for your records</li>
               </ul>
           </div>

           <p><a href="{settings.SITE_URL}/tenant/dashboard/" style="background: #00bfff; color: white; padding: 10px 20px; text-decoration: none; border-radius: 4px;">View Dashboard</a></p>

           <p>Welcome aboard!</p>
           """

        send_mail(
            subject,
            f"Check-in approved for {checkin_request.room.room_number}",
            settings.DEFAULT_FROM_EMAIL,
            [user_email],
            html_message=html_message
        )

    @staticmethod
    def send_checkin_rejected(checkin_request, reason=''):
        """Send email when check-in is rejected"""
        subject = '❌ Check-in Request Update'
        user_email = checkin_request.tenant.user.email

        html_message = f"""
           <h2>Check-in Request Status</h2>
           <p>Hi {checkin_request.tenant.user.get_full_name()},</p>
           <p>Unfortunately, your check-in request has been rejected.</p>

           {f'<p><strong>Reason:</strong> {reason}</p>' if reason else ''}

           <p>Please contact the administration office for more information.</p>
           <p><a href="{settings.SITE_URL}/dashboard/">View Dashboard</a></p>
           """

        send_mail(
            subject,
            "Check-in request rejected",
            settings.DEFAULT_FROM_EMAIL,
            [user_email],
            html_message=html_message
        )

    @staticmethod
    def send_checkout_approved(checkout_request):
        """Send email when check-out is approved"""
        subject = '✅ Check-out Approved'
        user_email = checkout_request.tenant.user.email

        balance = checkout_request.final_balance
        refund = checkout_request.refund_amount

        html_message = f"""
           <h2>🚪 Check-out Approved</h2>
           <p>Hi {checkout_request.tenant.user.get_full_name()},</p>
           <p>Your check-out request has been approved and room inspection is complete.</p>

           <div style="background: #f0f8ff; padding: 20px; border-radius: 8px; margin: 20px 0;">
               <h3>Check-out Details:</h3>
               <p><strong>Room:</strong> {checkout_request.room.room_number}</p>
               <p><strong>Check-out Date:</strong> {checkout_request.actual_checkout_date.strftime('%B %d, %Y')}</p>
               <p><strong>Room Condition:</strong> {checkout_request.room_condition or 'Inspected'}</p>
           </div>

           <div style="background: {'#d4edda' if refund > 0 else '#f8d7da'}; padding: 20px; border-radius: 8px; margin: 20px 0;">
               <h3>💰 Financial Settlement:</h3>
               <p style="font-size: 24px; margin: 10px 0;">
                   <strong>Final Balance:</strong> ${balance:.2f}
               </p>
               {f'<p style="font-size: 20px; color: #28a745;"><strong>Refund Due:</strong> ${refund:.2f}</p>' if refund > 0 else ''}
               {f'<p style="color: #721c24;">Please settle the outstanding balance of ${balance:.2f}</p>' if balance > 0 else ''}
           </div>

           {f'<div style="background: #fff3cd; padding: 15px; border-radius: 8px;"><p><strong>Damages Noted:</strong></p><p>{checkout_request.damages_noted}</p></div>' if checkout_request.damages_noted else ''}

           <p>Thank you for staying with us!</p>
           <p><a href="{settings.SITE_URL}/checkout/status/{checkout_request.id}/">View Full Details</a></p>
           """

        send_mail(
            subject,
            f"Check-out approved - Balance: ${balance:.2f}",
            settings.DEFAULT_FROM_EMAIL,
            [user_email],
            html_message=html_message
        )

    @staticmethod
    def send_balance_reminder(tenant, balance):
        """Send reminder about outstanding balance"""
        subject = '💰 Payment Reminder - Outstanding Balance'
        user_email = tenant.user.email

        html_message = f"""
           <h2>Payment Reminder</h2>
           <p>Hi {tenant.user.get_full_name()},</p>
           <p>This is a friendly reminder about your account balance.</p>

           <div style="background: #fff3cd; padding: 20px; border-radius: 8px; margin: 20px 0;">
               <p style="font-size: 24px; margin: 0;">
                   <strong>Outstanding Balance:</strong> 
                   <span style="color: #dc3545;">${balance:.2f}</span>
               </p>
           </div>

           <div style="background: #f0f8ff; padding: 15px; border-radius: 8px; margin: 20px 0;">
               <h4>Payment Details:</h4>
               <p><strong>Room:</strong> {tenant.room.room_number if tenant.room else 'N/A'}</p>
               <p><strong>Monthly Rent:</strong> ${tenant.monthly_rent}</p>
               <p><strong>Check-in Date:</strong> {tenant.check_in_date.strftime('%B %d, %Y') if tenant.check_in_date else 'N/A'}</p>
           </div>

           <p>Please upload your payment proof in the dashboard to keep your account up to date.</p>
           <p><a href="{settings.SITE_URL}/payments/" style="background: #00bfff; color: white; padding: 10px 20px; text-decoration: none; border-radius: 4px;">Upload Payment Proof</a></p>

           <p style="font-size: 12px; color: #666;">If you've already made a payment, please allow time for processing.</p>
           """

        send_mail(
            subject,
            f"Outstanding balance: ${balance:.2f}",
            settings.DEFAULT_FROM_EMAIL,
            [user_email],
            html_message=html_message
        )

    @staticmethod
    def send_monthly_payment_reminder(tenant, month):
        """Send reminder for monthly payment"""
        subject = f'📅 Rent Due - {month.strftime("%B %Y")}'
        user_email = tenant.user.email

        html_message = f"""
           <h2>Monthly Rent Reminder</h2>
           <p>Hi {tenant.user.get_full_name()},</p>
           <p>Your rent for <strong>{month.strftime('%B %Y')}</strong> is now due.</p>

           <div style="background: #f0f8ff; padding: 20px; border-radius: 8px; margin: 20px 0;">
               <p style="font-size: 20px; margin: 0;">
                   <strong>Amount Due:</strong> ${tenant.monthly_rent}
               </p>
               <p><strong>Room:</strong> {tenant.room.room_number if tenant.room else 'N/A'}</p>
               <p><strong>Due Date:</strong> {month.strftime('%B 5, %Y')}</p>
           </div>

           <p>Please upload your payment proof to avoid late fees.</p>
           <p><a href="{settings.SITE_URL}/payments/" style="background: #28a745; color: white; padding: 10px 20px; text-decoration: none; border-radius: 4px;">Upload Payment Proof</a></p>

           <p>Thank you for your prompt payment!</p>
           """

        send_mail(
            subject,
            f"Rent due: ${tenant.monthly_rent}",
            settings.DEFAULT_FROM_EMAIL,
            [user_email],
            html_message=html_message
        )