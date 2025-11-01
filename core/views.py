from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.auth.models import User
from django.views.decorators.http import require_POST
from django.http import JsonResponse
from django.utils import timezone
from datetime import timedelta
from .models import *
from .forms import *
from .exports import ExportManager
from django.db.models import Sum, Count, Q, Avg
from .two_factor import TwoFactorAuth
import json


def register(request):
    if request.method == 'POST':
        form = UserRegistrationForm(request.POST)
        if form.is_valid():
            username = form.cleaned_data['username']
            email = form.cleaned_data['email']
            first_name = form.cleaned_data['first_name']
            last_name = form.cleaned_data['last_name']
            password = form.cleaned_data['password']
            gender = form.cleaned_data['gender']

            user = User.objects.create_user(
                username=username,
                email=email,
                first_name=first_name,
                last_name=last_name,
                password=password,
            )

            UserProfile.objects.update_or_create(
                user=user,
                defaults={'role': 'applicant', 'gender': gender}
            )

            login(request, user)
            return redirect('dashboard')
    else:
        form = UserRegistrationForm()

    return render(request, 'core/register.html', {'form': form})


def login_view(request):
    error = None
    username = ''
    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')
        user = authenticate(request, username=username, password=password)
        if user:
            login(request, user)
            profile, _ = UserProfile.objects.get_or_create(user=user)
            # Check if 2FA is enabled
            if profile.two_factor_enabled:
                return redirect('verify_2fa')
            return redirect('dashboard')
        else:
            error = 'Invalid credentials'
    return render(request, 'core/login.html', {'error': error, 'username': username})


def logout_view(request):
    logout(request)
    return redirect('login')


@login_required(login_url='login')
def dashboard(request):
    user = request.user

    # Try to obtain profile; if genuinely missing, handle gracefully
    try:
        profile = UserProfile.objects.get(user=user)
    except UserProfile.DoesNotExist:
        # Optional: redirect user to profile creation page, or create one
        profile = UserProfile.objects.create(user=user)

    context = {'profile': profile}

    if profile.role == 'applicant':
        applications = user.applications.all()
        context['applications'] = applications

    elif profile.role == 'tenant':
        try:
            tenant = Tenant.objects.get(user=user)
            context['tenant'] = tenant
            context['payments'] = tenant.payments.all()
            context['infractions'] = tenant.infractions.all()
            context['maintenance'] = tenant.maintenance_requests.all()
        except Tenant.DoesNotExist:
            context['missing_tenant'] = True

    elif profile.role == 'admin':
        context['rooms'] = Room.objects.all()
        context['applications'] = Application.objects.all()
        context['payments'] = Payment.objects.all()
        context['users'] = User.objects.all()

    return render(request, 'core/dashboard.html', context)


@login_required(login_url='login')
def room_list(request):
    profile, _ = UserProfile.objects.get_or_create(user=request.user)

    # Base queryset with bed counts
    rooms = Room.objects.annotate(
        total_beds=Count('beds', distinct=True),
        occupied_beds=Count('beds', filter=Q(beds__status='occupied'), distinct=True),
        available_beds=Count('beds', filter=Q(beds__status='available'), distinct=True),
        reserved_beds=Count('beds', filter=Q(beds__status='reserved'), distinct=True)
    )

    # Filter by gender section for applicants
    if profile.role == 'applicant':
        if profile.gender:
            try:
                section = Section.objects.get(gender=profile.gender)
                rooms = rooms.filter(section=section)
                # Only show rooms with available beds for applicants
                rooms = rooms.filter(available_beds__gt=0)
            except Section.DoesNotExist:
                rooms = Room.objects.none()
        else:
            rooms = Room.objects.none()

    return render(request, 'core/room_list.html', {'rooms': rooms, 'profile': profile})


from django.utils import timezone
from datetime import timedelta


@login_required(login_url='login')
def apply_for_bed(request, bed_id):
    bed = get_object_or_404(Bed, id=bed_id)

    # Gender check: Only apply for beds in applicant's section
    profile = request.user.userprofile
    if bed.room.section.gender and bed.room.section.gender != profile.gender:
        # Optional: add a message!
        return redirect('room_list')

    # Prevent duplicate active applications for this bed by this user
    active_statuses = ['pending', 'pre-approved', 'final-approved']
    if Application.objects.filter(user=request.user, bed=bed, status__in=active_statuses).exists():
        # Optional: add a notification
        return redirect('dashboard')

    if bed.status != 'available':
        return redirect('room_list')
    active_statuses = ['pending', 'pre-approved', 'final-approved']

    if Application.objects.filter(user=request.user, status__in=active_statuses).exists():
        # Block applying, show a notification or redirect with a message
        Notification.objects.create(
            user=request.user,
            title="Application Not Allowed",
            message="You must complete or withdraw your current application before applying for another bed."
        )
        return redirect('dashboard')

    if request.method == 'POST':
        app = Application.objects.create(
            user=request.user,
            bed=bed,
            status='pending',
            proof_deadline=timezone.now() + timedelta(days=7)
        )
        bed.status = 'reserved'
        bed.save()

        Notification.objects.create(
            user=request.user,
            title="Application Submitted",
            message=f"Your application for {bed} is pending admin approval."
        )
        AuditLog.objects.create(
            user=request.user,
            action='Apply for Bed',
            description=f"Applied for {bed}"
        )
        return redirect('dashboard')


@login_required(login_url='login')
def upload_proof(request, app_id):
    app = get_object_or_404(Application, id=app_id, user=request.user)

    if request.method == 'POST':
        if 'proof_file' in request.FILES:
            app.proof_file = request.FILES['proof_file']
            app.save()
            return redirect('dashboard')

    return render(request, 'core/upload_proof.html', {'app': app})


@login_required(login_url='login')
def withdraw_application(request, app_id):
    app = get_object_or_404(Application, id=app_id, user=request.user)
    if request.method == 'POST':
        if app.status in ['pending', 'pre-approved']:
            app.status = 'withdrawn'
            app.save()
            # Unreserve the bed
            bed = app.bed
            if bed.status == 'reserved':
                bed.status = 'available'
                bed.save()
            Notification.objects.create(
                user=request.user,
                title="Application Withdrawn",
                message=f"You have withdrawn your application for {bed}."
            )
            AuditLog.objects.create(
                user=request.user,
                action='Withdraw Application',
                description=f"Withdrew application #{app.id} for {bed}"
            )
            messages.success(request, "Application withdrawn and bed is now available.")
        else:
            messages.error(request, "Cannot withdraw at this stage.")
    return redirect('dashboard')



@login_required(login_url='login')
def admin_applications(request):
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    if profile.role != 'admin':
        return redirect('dashboard')

    applications = Application.objects.all()
    return render(request, 'core/admin_applications.html', {'applications': applications})


def is_admin(user):
    return hasattr(user, 'userprofile') and user.userprofile.role == 'admin'


@login_required
@user_passes_test(is_admin)
def admin_preapprove_application(request, app_id):
    if request.method == 'POST':
        app = get_object_or_404(Application, id=app_id)
        if app.status == 'pending':
            app.status = 'pre-approved'
            app.save()
            messages.success(request, "Initial approval complete.")
        else:
            messages.error(request, "Wrong application status for initial approval.")
    return redirect(request.META.get('HTTP_REFERER', '/admin/applications/'))


from django.contrib.auth.decorators import login_required, user_passes_test
from django.shortcuts import get_object_or_404, redirect
from django.contrib import messages
from .models import Application, UserProfile, Tenant

@login_required
@user_passes_test(is_admin)
def admin_finalapprove_application(request, app_id):
    if request.method == 'POST':
        app = get_object_or_404(Application, id=app_id)
        if app.status == 'pre-approved':
            app.status = 'final-approved'
            app.save()

            # Set user role to tenant
            profile = UserProfile.objects.get(user=app.user)
            profile.role = 'tenant'
            profile.save()

            # Create Tenant record if not already present
            tenant, created = Tenant.objects.get_or_create(
                user=app.user,
                defaults={
                    'bed': app.bed,
                    'monthly_rent': 0,    # Set as needed per your logic
                    'down_payment': 0,    # Set as needed per your logic
                }
            )
            # If already exists, update bed assignment if needed
            if not created and tenant.bed != app.bed:
                tenant.bed = app.bed
                tenant.save()

            # Notification to the user
            Notification.objects.create(
                user=app.user,
                title="Congratulations!",
                message=f"Your application is fully approved. You are now a tenant and have been assigned to {app.bed}."
            )

            # Audit log
            AuditLog.objects.create(
                user=request.user,
                action='Final Application Approval',
                description=f"Final approved application {app.id} and promoted {app.user.username} to tenant of bed {app.bed}."
            )

            messages.success(request, "Final approval complete. Applicant is now a tenant.")
        else:
            messages.error(request, "Wrong application status for final approval.")
    return redirect(request.META.get('HTTP_REFERER', '/admin/applications/'))


@login_required(login_url='login')
@user_passes_test(is_admin)
def reject_application(request, app_id):
    if request.method == 'POST':
        app = get_object_or_404(Application, id=app_id)
        if app.status in ['pending', 'pre-approved']:
            app.status = 'rejected'
            app.save()
            # Unreserve the bed
            bed = app.bed
            if bed.status == 'reserved':
                bed.status = 'available'
                bed.save()
            AuditLog.objects.create(
                user=request.user,
                action='Reject Application',
                description=f"Rejected application {app.id} for user {app.user.username}"
            )
            Notification.objects.create(
                user=app.user,
                title="Application Rejected",
                message=f"Your application for bed {bed} was rejected. You may now apply for another bed."
            )
            messages.success(request, "Application rejected and bed unreserved.")
        else:
            messages.warning(request, "Application cannot be rejected at this stage.")
    return redirect(request.META.get('HTTP_REFERER', '/admin/applications/'))


@login_required(login_url='login')
@user_passes_test(is_admin)
def reverse_rejection(request, app_id):
    if request.method == 'POST':
        app = get_object_or_404(Application, id=app_id)

        if app.status != 'rejected':
            messages.error(request, "Only rejected applications can be reversed.")
            return redirect(request.META.get('HTTP_REFERER', '/admin/applications/'))

        original_bed = app.bed

        # Check if original bed is available
        if original_bed.status == 'available':
            assigned_bed = original_bed
        else:
            # Find a new available bed in the same section/gender
            user_gender = app.user.userprofile.gender
            available_beds = Bed.objects.filter(
                room__section__gender=user_gender,
                status='available'
            ).exclude(id=original_bed.id)
            if available_beds.exists():
                assigned_bed = available_beds.first()
                app.bed = assigned_bed
            else:
                messages.error(request, "No available slot matching the user's gender. Cannot reverse.")
                return redirect(request.META.get('HTTP_REFERER', '/admin/applications/'))

        # Set bed to reserved again and update application status
        assigned_bed.status = 'reserved'
        assigned_bed.save()

        app.status = 'pending'  # or 'pre-approved' based on your flow
        app.save()

        Notification.objects.create(
            user=app.user,
            title="Application Reinstated",
            message=f"Your application has been reopened and you have been assigned bed {assigned_bed}."
        )
        AuditLog.objects.create(
            user=request.user,
            action='Reverse Application Rejection',
            description=(
                f"Reversed rejection for application {app.id} - "
                f"assigned bed {assigned_bed} to user {app.user.username}"
            )
        )
        messages.success(
            request, f"Rejection reversed. Application reopened and assigned bed {assigned_bed}."
        )
    return redirect(request.META.get('HTTP_REFERER', '/admin/applications/'))



@login_required(login_url='login')
def tenant_payments(request):
    """View payment history and status"""
    profile, _ = UserProfile.objects.get_or_create(user=request.user)

    if profile.role == 'tenant':
        try:
            tenant = Tenant.objects.get(user=request.user)
            payments = tenant.payments.all().order_by('-month')

            # Calculate statistics
            total_amount = payments.aggregate(Sum('amount'))['amount__sum'] or 0
            approved_count = payments.filter(proof_status='approved').count()
            pending_count = payments.filter(proof_status='pending').count()

            context = {
                'profile': profile,
                'tenant': tenant,
                'payments': payments,
                'total_amount': f"{total_amount:.2f}",
                'approved_count': approved_count,
                'pending_count': pending_count,
            }
            return render(request, 'core/tenant_payments.html', context)
        except Tenant.DoesNotExist:
            return redirect('dashboard')

    elif profile.role == 'admin':
        # Admin can view all payments
        payments = Payment.objects.select_related('tenant__user').order_by('-month')

        # Calculate statistics
        total_amount = payments.aggregate(Sum('amount'))['amount__sum'] or 0
        approved_count = payments.filter(proof_status='approved').count()
        pending_count = payments.filter(proof_status='pending').count()

        context = {
            'profile': profile,
            'payments': payments,
            'total_amount': f"{total_amount:.2f}",
            'approved_count': approved_count,
            'pending_count': pending_count,
        }
        return render(request, 'core/tenant_payments.html', context)

    else:
        return redirect('dashboard')


@login_required(login_url='login')
def maintenance_requests(request):
    profile, _ = UserProfile.objects.get_or_create(user=request.user)

    if profile.role == 'tenant':
        try:
            tenant = Tenant.objects.get(user=request.user)
        except Tenant.DoesNotExist:
            return redirect('dashboard')

        maintenance = tenant.maintenance_requests.all()
        if request.method == 'POST':
            form = MaintenanceRequestForm(request.POST)
            if form.is_valid():
                req = form.save(commit=False)
                req.tenant = tenant
                req.save()
                return redirect('maintenance_requests')
        else:
            form = MaintenanceRequestForm()
        return render(request, 'core/maintenance_requests.html', {
            'maintenance': maintenance,
            'form': form
        })
    return redirect('dashboard')


@login_required(login_url='login')
def notifications(request):
    notifications = request.user.notifications.all().order_by('-created_at')
    return render(request, 'core/notifications.html', {'notifications': notifications})


@login_required(login_url='login')
def password_change(request):
    profile, _ = UserProfile.objects.get_or_create(user=request.user)


@login_required(login_url='login')
def password_change_view(request):
    if request.method == 'POST':
        form = PasswordChangeForm(request.POST)
        if form.is_valid():
            user = request.user
            current_password = form.cleaned_data['current_password']
            new_password = form.cleaned_data['new_password']

            # Verify current password
            if not user.check_password(current_password):
                messages.error(request, 'Current password is incorrect.')
                return render(request, 'core/password_change.html', {'form': form})

            # Change password
            user.set_password(new_password)
            user.save()

            messages.success(request, 'Password changed successfully!')
            return redirect('dashboard')
    else:
        form = PasswordChangeForm()

    return render(request, 'core/password_change.html', {'form': form})


@login_required(login_url='login')
def admin_reports(request):
    """Advanced analytics and reporting dashboard"""
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    if profile.role != 'admin':
        return redirect('dashboard')

    # Date range for reports (default: last 30 days)
    days = int(request.GET.get('days', 30))
    start_date = timezone.now() - timedelta(days=days)

    # Application Statistics
    total_applications = Application.objects.count()
    pending_apps = Application.objects.filter(status='pending').count()
    approved_apps = Application.objects.filter(status='approved').count()
    rejected_apps = Application.objects.filter(status='rejected').count()

    approval_rate = (approved_apps / total_applications * 100) if total_applications > 0 else 0

    # Payment Statistics
    all_payments = Payment.objects.all()
    total_revenue = all_payments.aggregate(Sum('amount'))['amount__sum'] or 0
    pending_payments = all_payments.filter(proof_status='pending').count()
    approved_payments = all_payments.filter(proof_status='approved').count()

    overdue_payments = all_payments.filter(
        proof_status='pending',
        month__lt=timezone.now().date()
    ).count()

    # Occupancy Statistics
    total_beds = Bed.objects.count()
    occupied_beds = Bed.objects.filter(status='occupied').count()
    available_beds = Bed.objects.filter(status='available').count()
    reserved_beds = Bed.objects.filter(status='reserved').count()

    occupancy_rate = (occupied_beds / total_beds * 100) if total_beds > 0 else 0

    # Tenant Statistics
    total_tenants = Tenant.objects.count()
    avg_rent = Tenant.objects.aggregate(Avg('monthly_rent'))['monthly_rent__avg'] or 0

    # Recent activity
    recent_applications = Application.objects.select_related('user', 'bed').order_by('-created_at')[:10]
    recent_payments = Payment.objects.select_related('tenant__user').order_by('-created_at')[:10]

    # Infraction Statistics
    total_infractions = Infraction.objects.count()
    total_charges = Infraction.objects.aggregate(Sum('charge_amount'))['charge_amount__sum'] or 0

    # Maintenance Statistics
    open_maintenance = MaintenanceRequest.objects.filter(status='open').count()
    total_maintenance = MaintenanceRequest.objects.count()

    context = {
        'profile': profile,
        'total_applications': total_applications,
        'pending_apps': pending_apps,
        'approved_apps': approved_apps,
        'rejected_apps': rejected_apps,
        'approval_rate': f"{approval_rate:.1f}%",
        'total_revenue': f"${total_revenue:.2f}",
        'pending_payments': pending_payments,
        'approved_payments': approved_payments,
        'overdue_payments': overdue_payments,
        'total_beds': total_beds,
        'occupied_beds': occupied_beds,
        'available_beds': available_beds,
        'reserved_beds': reserved_beds,
        'occupancy_rate': f"{occupancy_rate:.1f}%",
        'total_tenants': total_tenants,
        'avg_rent': f"${avg_rent:.2f}",
        'total_infractions': total_infractions,
        'total_charges': f"${total_charges:.2f}",
        'open_maintenance': open_maintenance,
        'total_maintenance': total_maintenance,
        'recent_applications': recent_applications,
        'recent_payments': recent_payments,
        'days': days,
    }

    return render(request, 'core/admin_reports.html', context)


@login_required(login_url='login')
def export_data(request):
    """Handle data exports (CSV/PDF)"""
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    if profile.role != 'admin':
        return redirect('dashboard')

    export_type = request.GET.get('type')
    format_type = request.GET.get('format', 'csv')  # csv or pdf

    if export_type == 'applications':
        apps = Application.objects.select_related('user', 'bed')
        if format_type == 'pdf':
            return ExportManager.export_applications_pdf(apps)
        return ExportManager.export_applications_csv(apps)

    elif export_type == 'payments':
        payments = Payment.objects.select_related('tenant')
        return ExportManager.export_payments_csv(payments)

    elif export_type == 'tenants':
        tenants = Tenant.objects.select_related('user', 'bed')
        return ExportManager.export_tenants_csv(tenants)

    elif export_type == 'occupancy':
        rooms = Room.objects.prefetch_related('beds')
        if format_type == 'pdf':
            return ExportManager.export_occupancy_pdf(rooms)
        return ExportManager.export_occupancy_csv(rooms)

    return redirect('admin_reports')


@login_required(login_url='login')
def setup_2fa(request):
    """Setup two-factor authentication"""

    user = request.user
    profile, _ = UserProfile.objects.get_or_create(user=user)

    if request.method == 'POST':
        if 'setup' in request.POST:
            # Generate new secret
            secret = TwoFactorAuth.generate_secret()
            qr_code, uri = TwoFactorAuth.get_qr_code(user.username, secret)

            request.session['2fa_secret'] = secret

            context = {
                'qr_code': qr_code,
                'secret': secret,
                'uri': uri
            }
            return render(request, 'core/setup_2fa.html', context)

        elif 'verify' in request.POST:
            token = request.POST.get('token')
            secret = request.session.get('2fa_secret')

            if TwoFactorAuth.verify_token(secret, token):
                # Generate backup codes
                import secrets
                backup_codes = [secrets.token_hex(4) for _ in range(10)]

                profile.two_factor_secret = secret
                profile.two_factor_enabled = True
                profile.backup_codes = json.dumps(backup_codes)
                profile.save()

                return render(request, 'core/2fa_backup_codes', {
                    'backup_codes': backup_codes
                })
            else:
                return render(request, 'core/setup_2fa.html', {
                    'error': 'Invalid token'
                })

    return render(request, 'core/2fa_backup_codes.html')


@login_required(login_url='login')
def verify_2fa(request):
    """Verify 2FA token during login"""
    if request.method == 'POST':
        token = request.POST.get('token')
        user = request.user
        profile, _ = UserProfile.objects.get_or_create(user=user)

        if profile.two_factor_enabled:
            from .two_factor import TwoFactorAuth
            import json

            # Check TOTP token
            if TwoFactorAuth.verify_token(profile.two_factor_secret, token):
                request.session['2fa_verified'] = True
                return redirect('dashboard')

            # Check backup code
            backup_codes = json.loads(profile.backup_codes or '[]')
            if token in backup_codes:
                backup_codes.remove(token)
                profile.backup_codes = json.dumps(backup_codes)
                profile.save()
                request.session['2fa_verified'] = True
                return redirect('dashboard')

            return render(request, 'core/verify_2fa.html', {
                'error': 'Invalid code'
            })

    return render(request, 'core/verify_2fa.html')


@login_required(login_url='login')
def disable_2fa(request):
    """Disable two-factor authentication"""
    if request.method == 'POST':
        password = request.POST.get('password')
        from django.contrib.auth import authenticate

        user = authenticate(username=request.user.username, password=password)
        if user:
            profile = user.userprofile
            profile.two_factor_enabled = False
            profile.two_factor_secret = ''
            profile.backup_codes = ''
            profile.save()
            return render(request, 'core/2fa_disabled.html')
        else:
            return render(request, 'core/disable_2fa.html', {
                'error': 'Incorrect password'
            })

    return render(request, 'core/disable_2fa.html')


@login_required(login_url='login')
def infractions(request):
    """View tenant infractions and charges"""
    profile, _ = UserProfile.objects.get_or_create(user=request.user)

    if profile.role == 'tenant':
        try:
            tenant = Tenant.objects.get(user=request.user)
            infractions = tenant.infractions.all()
            total_charges = infractions.aggregate(Sum('charge_amount'))['charge_amount__sum'] or 0

            context = {
                'infractions': infractions,
                'total_charges': total_charges,
                'tenant': tenant
            }
            return render(request, 'core/infractions.html', context)
        except Tenant.DoesNotExist:
            return redirect('dashboard')
    elif profile.role == 'admin':
        # Admin can view all infractions
        infractions = Infraction.objects.all()
        total_charges = infractions.aggregate(Sum('charge_amount'))['charge_amount__sum'] or 0
        context = {
            'infractions': infractions,
            'total_charges': total_charges,
        }
        return render(request, 'core/infractions.html', context)

    return redirect('dashboard')

@login_required(login_url='login')
def upload_payment_proof(request, payment_id):
    payment = get_object_or_404(Payment, id=payment_id, tenant__user=request.user)
    if request.method == 'POST' and 'proof_file' in request.FILES:
        payment.proof_file = request.FILES['proof_file']
        payment.proof_status = 'pending'
        payment.last_uploaded = timezone.now()
        payment.save()

        # Notify all admins
        for admin in User.objects.filter(userprofile__role='admin'):
            Notification.objects.create(
                user=admin,
                title="New Payment Proof Uploaded",
                message=f"{request.user.username} uploaded payment proof for {payment.month.strftime('%B %Y')}. Please review."
            )

        Notification.objects.create(
            user=request.user,
            title="Payment Proof Uploaded",
            message="Your payment proof has been submitted and is awaiting admin review."
        )
        return redirect('tenant_payments')

    return render(request, 'core/upload_payment_proof.html', {'payment': payment})

@login_required(login_url='login')
@user_passes_test(is_admin)
def review_payment_proof(request, payment_id):
    payment = get_object_or_404(Payment, id=payment_id)
    if request.method == 'POST':
        action = request.POST.get('action')
        new_amount = request.POST.get('amount')

        if new_amount:
            payment.amount = new_amount  # Admin set/correct amount

        if action == 'approve':
            payment.proof_status = 'approved'
            payment.approved_at = timezone.now()
            # Notify tenant and remove admin notification
            Notification.objects.create(
                user=payment.tenant.user,
                title="Payment Approved",
                message=f"Your payment for {payment.month.strftime('%B %Y')} was approved. Amount credited: {payment.amount}."
            )
        elif action == 'reject':
            payment.proof_status = 'rejected'
            Notification.objects.create(
                user=payment.tenant.user,
                title="Payment Rejected",
                message=f"Your payment proof for {payment.month.strftime('%B %Y')} was rejected. Please re-upload or contact admin."
            )

        payment.save()
        return redirect('admin_payment_reviews')

    return render(request, 'core/review_payment_proof.html', {'payment': payment})

@login_required(login_url='login')
@user_passes_test(is_admin)
def edit_payment_amount(request, payment_id):
    payment = get_object_or_404(Payment, id=payment_id)
    if request.method == 'POST':
        new_amount = request.POST.get('amount')
        if new_amount:
            payment.amount = new_amount
            payment.save()
            messages.success(request, "Payment amount updated.")
        return redirect('admin_payment_reviews')
    return render(request, 'core/edit_payment_amount.html', {'payment': payment})



