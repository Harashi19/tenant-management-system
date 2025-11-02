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

    rooms = Room.objects.all()
    if profile.role == 'applicant':
        if profile.gender:
            try:
                section = Section.objects.get(gender=profile.gender)
                rooms = rooms.filter(section=section)

            except Section.DoesNotExist:
                rooms = Room.objects.none()
        else:
            rooms = Room.objects.none()

    # Show only rooms with slots
    available_rooms = [room for room in rooms if room.available_slots > 0]
    return render(request, 'core/room_list.html', {'rooms': available_rooms, 'profile': profile})


@login_required(login_url='login')
def apply_for_room(request, room_id):
    room = get_object_or_404(Room, id=room_id)
    profile = request.user.userprofile

    # Gender check: Only apply for rooms in applicant's section
    if room.section.gender and room.section.gender != profile.gender:
        return redirect('room_list')

    # Only allow if applicant doesn't already have an active application in any room
    active_statuses = ['pending', 'pre-approved', 'final-approved']
    if Application.objects.filter(user=request.user, status__in=active_statuses).exists():
        Notification.objects.create(
            user=request.user,
            title="Application Not Allowed",
            message="You must complete or withdraw your current application before applying for another room."
        )
        return redirect('dashboard')

    # Ensure capacity not full
    if room.available_slots <= 0:
        messages.error(request, "This room is already full.")
        return redirect('room_list')

    if request.method == 'POST':
        app = Application.objects.create(
            user=request.user,
            room=room,
            status='pending',
            proof_deadline=timezone.now() + timedelta(days=7)
        )
        Notification.objects.create(
            user=request.user,
            title="Application Submitted",
            message=f"Your application for {room} is pending admin approval."
        )
        AuditLog.objects.create(
            user=request.user,
            action='Apply for Room',
            description=f"Applied for {room}"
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
            Notification.objects.create(
                user=request.user,
                title="Application Withdrawn",
                message=f"You have withdrawn your application for {app.room}."
            )
            AuditLog.objects.create(
                user=request.user,
                action='Withdraw Application',
                description=f"Withdrew application #{app.id} for {app.room}"
            )
            messages.success(request, "Application withdrawn and room slot is now available.")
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
                    'room': app.room,
                    'monthly_rent': 90,  # Set as needed per your logic
                    'down_payment': 0,  # Set as needed per your logic
                }
            )
            # If already exists, update room assignment if needed
            if not created and tenant.room != app.room:
                tenant.room = app.room
                tenant.save()

            Notification.objects.create(
                user=app.user,
                title="Congratulations!",
                message=f"Your application is fully approved. You are now a tenant in {app.room}."
            )

            AuditLog.objects.create(
                user=request.user,
                action='Final Application Approval',
                description=f"Final approved application {app.id} and promoted {app.user.username} to tenant of room {app.room}."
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
            AuditLog.objects.create(
                user=request.user,
                action='Reject Application',
                description=f"Rejected application {app.id} for user {app.user.username}"
            )
            Notification.objects.create(
                user=app.user,
                title="Application Rejected",
                message=f"Your application for room {app.room} was rejected. You may now apply for another room."
            )
            messages.success(request, "Application rejected.")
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

        original_room = app.room

        # Check if original room has capacity
        if original_room.available_slots() > 0:
            assigned_room = original_room
        else:
            # Find a different room in same section/gender with available slot
            user_gender = app.user.userprofile.gender
            available_rooms = Room.objects.filter(
                section__gender=user_gender
            )
            # Only rooms with slots
            available_rooms = [room for room in available_rooms if
                               room.available_slots() > 0 and room.id != original_room.id]
            if available_rooms:
                assigned_room = available_rooms[0]
                app.room = assigned_room
            else:
                messages.error(request, "No available slot matching the user's gender/section. Cannot reverse.")
                return redirect(request.META.get('HTTP_REFERER', '/admin/applications/'))

        app.status = 'pending'  # or 'pre-approved' based on your flow
        app.save()

        Notification.objects.create(
            user=app.user,
            title="Application Reinstated",
            message=f"Your application has been reopened and you have been assigned to room {assigned_room}."
        )
        AuditLog.objects.create(
            user=request.user,
            action='Reverse Application Rejection',
            description=(
                f"Reversed rejection for application {app.id} - "
                f"assigned room {assigned_room} to user {app.user.username}"
            )
        )
        messages.success(
            request, f"Rejection reversed. Application reopened and assigned room {assigned_room}."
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

    # Total "beds" is now total slots (sum of all room capacities)
    total_slots = Room.objects.aggregate(total=Sum('capacity'))['total'] or 0
    # Occupied is number of tenants currently assigned to rooms
    occupied_slots = Tenant.objects.exclude(room=None).count()
    # Applications that are still blocking available slots (pending, pre-approved, final-approved)
    blocking_statuses = ['pending', 'pre-approved', 'final-approved']
    reserved_slots = Application.objects.filter(
        status__in=blocking_statuses
    ).count()
    # Available = total - (occupied + reserved)
    available_slots = total_slots - (occupied_slots + reserved_slots)

    # Tenant Statistics
    total_tenants = Tenant.objects.count()
    avg_rent = Tenant.objects.aggregate(Avg('monthly_rent'))['monthly_rent__avg'] or 0

    # Recent activity
    recent_applications = Application.objects.select_related('user', 'room').order_by('-created_at')[:10]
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
        'total_slots': total_slots,
        'occupied_slots': occupied_slots,
        'reserved_slots': reserved_slots,
        'available_slots': available_slots,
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
    from .two_factor import TwoFactorAuth
    import json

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

                return render(request, 'core/2fa_backup_codes.html', {
                    'backup_codes': backup_codes
                })
            else:
                return render(request, 'core/setup_2fa.html', {
                    'error': 'Invalid token'
                })

    return render(request, 'core/setup_2fa.html')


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

@login_required(login_url='login')
@user_passes_test(is_admin)
def admin_room_add(request):
    if request.method == 'POST':
        form = RoomForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Room added.')
            return redirect('admin_room_list')
    else:
        form = RoomForm()
    return render(request, 'core/admin_room_form.html', {'form': form, 'action': 'Add'})

@login_required(login_url='login')
@user_passes_test(is_admin)
def admin_room_edit(request, room_id):
    room = get_object_or_404(Room, id=room_id)
    if request.method == 'POST':
        form = RoomForm(request.POST, instance=room)
        if form.is_valid():
            form.save()
            messages.success(request, 'Room updated.')
            return redirect('admin_room_list')
    else:
        form = RoomForm(instance=room)
    return render(request, 'core/admin_room_form.html', {'form': form, 'action': 'Edit', 'room': room})

@login_required(login_url='login')
@user_passes_test(is_admin)
def admin_room_delete(request, room_id):
    room = get_object_or_404(Room, id=room_id)
    if request.method == 'POST':
        room.delete()
        messages.success(request, 'Room deleted.')
        return redirect('admin_room_list')

    if room.tenants.exists():
        messages.error(request, "Cannot delete a room with assigned tenants.")
        return redirect('admin_room_list')

    return render(request, 'core/admin_room_confirm_delete.html', {'room': room})


@login_required(login_url='login')
@user_passes_test(is_admin)
def admin_room_list(request):
    rooms = Room.objects.all().order_by('section', 'room_number')
    return render(request, 'core/admin_room_list.html', {'rooms': rooms})


@login_required(login_url='login')
@user_passes_test(is_admin)
def admin_assign_tenant(request, room_id):
    room = get_object_or_404(Room, id=room_id)

    # Only applicants who aren't already tenants
    applicants = User.objects.filter(
        userprofile__role='applicant'
    ).exclude(tenant__isnull=False)

    if request.method == 'POST':
        user_id = request.POST.get('user_id')
        user = get_object_or_404(User, id=user_id)

        if room.available_slots() <= 0:
            messages.error(request, "Room is full. Cannot assign more tenants.")
            return redirect('admin_room_list')

        # Promote to tenant
        profile = user.userprofile
        profile.role = 'tenant'
        profile.save()

        Tenant.objects.create(
            user=user,
            room=room,
            monthly_rent=0,     # Or set default/ask form
            down_payment=0,     # Or set default/ask form
        )
        messages.success(request, f"{user.username} is now a tenant in {room}.")
        return redirect('admin_room_list')

    return render(request, 'core/admin_assign_tenant.html', {
        'room': room,
        'applicants': applicants,
        'current_capacity': room.current_occupancy,
        'total_capacity': room.capacity,
        'available_slots': room.available_slots,
    })

@login_required(login_url='login')
@user_passes_test(is_admin)
def admin_tenants_list(request):
    tenants = Tenant.objects.select_related('user', 'room', 'room__section').order_by('room__room_number', 'user__username')
    return render(request, 'core/admin_tenants_list.html', {'tenants': tenants})


@login_required
def my_applications(request):
    applications = request.user.applications.select_related('room').order_by('-created_at')
    return render(request, 'core/applications.html', {'applications': applications})


# ============================================================================
# CHECK-IN VIEWS
# ============================================================================

@login_required(login_url='login')
def initiate_checkin(request, tenant_id):
    """Tenant initiates check-in request after final approval"""
    tenant = get_object_or_404(Tenant, id=tenant_id, user=request.user)
    profile, _ = UserProfile.objects.get_or_create(user=request.user)

    # Check if already checked in
    if tenant.check_in_date and not tenant.check_out_date:
        messages.error(request, "You are already checked in.")
        return redirect('dashboard')

    # Check if there's a pending check-in request
    if CheckInRequest.objects.filter(
            tenant=tenant,
            status__in=['pending_tenant', 'pending_admin']
    ).exists():
        messages.error(request, "You already have a pending check-in request.")
        return redirect('dashboard')

    if request.method == 'POST':
        requested_date = request.POST.get('requested_checkin_date')

        # Create check-in request
        checkin_request = CheckInRequest.objects.create(
            tenant=tenant,
            room=tenant.room,
            requested_checkin_date=requested_date,
            status='pending_tenant'
        )

        AuditLog.objects.create(
            user=request.user,
            action='Initiate Check-in',
            description=f"Initiated check-in request for room {tenant.room.room_number}"
        )

        messages.success(request, "Check-in request created. Please confirm to proceed.")
        return redirect('confirm_checkin', request_id=checkin_request.id)

    context = {
        'tenant': tenant,
        'profile': profile,
        'today': timezone.now().date()
    }
    return render(request, 'core/initiate_checkin.html', context)


@login_required(login_url='login')
def confirm_checkin(request, request_id):
    """Tenant confirms check-in request and uploads documents"""
    checkin_request = get_object_or_404(
        CheckInRequest,
        id=request_id,
        tenant__user=request.user
    )

    if checkin_request.status != 'pending_tenant':
        messages.error(request, "This check-in request cannot be confirmed at this stage.")
        return redirect('dashboard')

    if request.method == 'POST':
        # Upload required documents
        if 'id_document' in request.FILES:
            checkin_request.id_document = request.FILES['id_document']

        if 'contract_signed' in request.FILES:
            checkin_request.contract_signed = request.FILES['contract_signed']

        # Tenant signature/confirmation
        checkin_request.tenant_signature = request.POST.get(
            'signature',
            request.user.get_full_name()
        )

        # Approve by tenant
        checkin_request.approve_by_tenant()

        # Notify admins
        for admin in User.objects.filter(userprofile__role='admin'):
            Notification.objects.create(
                user=admin,
                title="New Check-in Request",
                message=f"{request.user.username} has confirmed their check-in request and is awaiting admin approval."
            )

        AuditLog.objects.create(
            user=request.user,
            action='Confirm Check-in',
            description=f"Confirmed check-in request #{checkin_request.id}"
        )

        messages.success(request, "Check-in confirmed! Waiting for admin approval.")
        return redirect('checkin_status', request_id=checkin_request.id)

    return render(request, 'core/confirm_checkin.html', {
        'checkin_request': checkin_request
    })


@login_required(login_url='login')
def checkin_status(request, request_id):
    """View check-in request status"""
    checkin_request = get_object_or_404(
        CheckInRequest,
        id=request_id,
        tenant__user=request.user
    )

    return render(request, 'core/checkin_status.html', {
        'checkin_request': checkin_request
    })


@login_required(login_url='login')
@user_passes_test(is_admin)
def admin_checkin_requests(request):
    """Admin view all pending check-in requests"""
    profile, _ = UserProfile.objects.get_or_create(user=request.user)

    if profile.role != 'admin':
        return redirect('dashboard')

    pending_requests = CheckInRequest.objects.filter(
        status='pending_admin'
    ).select_related('tenant__user', 'room', 'room__section')

    return render(request, 'core/admin_checkin_requests.html', {
        'pending_requests': pending_requests,
        'profile': profile
    })


@login_required(login_url='login')
@user_passes_test(is_admin)
def admin_approve_checkin(request, request_id):
    """Admin approves check-in after verification"""
    profile, _ = UserProfile.objects.get_or_create(user=request.user)

    if profile.role != 'admin':
        return redirect('dashboard')

    checkin_request = get_object_or_404(CheckInRequest, id=request_id)

    if request.method == 'POST':
        action = request.POST.get('action')
        notes = request.POST.get('admin_notes', '')

        if action == 'approve':
            try:
                checkin_request.approve_by_admin(request.user, notes)

                # Notify tenant
                Notification.objects.create(
                    user=checkin_request.tenant.user,
                    title="Check-in Approved!",
                    message=f"Your check-in request has been approved. You are now checked in to {checkin_request.room.room_number}. "
                            f"Your first payment is due for {checkin_request.actual_checkin_date.strftime('%B %Y')}."
                )

                AuditLog.objects.create(
                    user=request.user,
                    action='Approve Check-in',
                    description=f"Approved check-in request #{checkin_request.id} for {checkin_request.tenant.user.username}"
                )

                # Send email
                from .emails import EmailManager
                EmailManager.send_checkin_approved(checkin_request)

                messages.success(request, f"Check-in approved for {checkin_request.tenant.user.username}")
            except ValueError as e:
                messages.error(request, str(e))

        elif action == 'reject':
            checkin_request.status = 'rejected'
            checkin_request.admin_notes = notes
            checkin_request.save()

            Notification.objects.create(
                user=checkin_request.tenant.user,
                title="Check-in Request Rejected",
                message=f"Your check-in request was rejected. Reason: {notes}"
            )

            AuditLog.objects.create(
                user=request.user,
                action='Reject Check-in',
                description=f"Rejected check-in request #{checkin_request.id} for {checkin_request.tenant.user.username}"
            )

            # Send email
            from .emails import EmailManager
            EmailManager.send_checkin_rejected(checkin_request, notes)

            messages.warning(request, "Check-in request rejected.")

        return redirect('admin_checkin_requests')

    return render(request, 'core/admin_approve_checkin.html', {
        'checkin_request': checkin_request,
        'profile': profile
    })


# ============================================================================
# CHECK-OUT VIEWS
# ============================================================================

@login_required(login_url='login')
def initiate_checkout(request):
    """Tenant initiates check-out request"""
    profile, _ = UserProfile.objects.get_or_create(user=request.user)

    try:
        tenant = Tenant.objects.get(user=request.user)
    except Tenant.DoesNotExist:
        messages.error(request, "You are not registered as a tenant.")
        return redirect('dashboard')

    # Check if already checked out
    if tenant.check_out_date:
        messages.error(request, "You have already checked out.")
        return redirect('dashboard')

    # Check if not checked in
    if not tenant.check_in_date:
        messages.error(request, "You must be checked in before you can check out.")
        return redirect('dashboard')

    # Check if there's a pending check-out request
    if CheckOutRequest.objects.filter(
            tenant=tenant,
            status__in=['pending_tenant', 'pending_admin']
    ).exists():
        messages.error(request, "You already have a pending check-out request.")
        return redirect('dashboard')

    if request.method == 'POST':
        requested_date = request.POST.get('requested_checkout_date')
        checkout_type = request.POST.get('checkout_type', 'normal')
        reason = request.POST.get('reason', '')

        # Create check-out request
        checkout_request = CheckOutRequest.objects.create(
            tenant=tenant,
            room=tenant.room,
            requested_checkout_date=requested_date,
            checkout_type=checkout_type,
            status='pending_tenant'
        )

        AuditLog.objects.create(
            user=request.user,
            action='Initiate Check-out',
            description=f"Initiated check-out request from room {tenant.room.room_number}"
        )

        messages.success(request, "Check-out request created. Please review your balance and confirm.")
        return redirect('confirm_checkout', request_id=checkout_request.id)

    # Calculate current balance
    balance = tenant.get_total_balance()

    context = {
        'tenant': tenant,
        'balance': balance,
        'profile': profile,
        'today': timezone.now().date()
    }
    return render(request, 'core/initiate_checkout.html', context)


@login_required(login_url='login')
def confirm_checkout(request, request_id):
    """Tenant confirms check-out request and reviews balance"""
    checkout_request = get_object_or_404(
        CheckOutRequest,
        id=request_id,
        tenant__user=request.user
    )

    if checkout_request.status != 'pending_tenant':
        messages.error(request, "This check-out request cannot be confirmed at this stage.")
        return redirect('dashboard')

    # Calculate balance
    balance = checkout_request.calculate_balance()

    if request.method == 'POST':
        reason = request.POST.get('reason', '')

        # Confirm by tenant
        checkout_request.approve_by_tenant(reason)

        # Notify admins
        for admin in User.objects.filter(userprofile__role='admin'):
            Notification.objects.create(
                user=admin,
                title="New Check-out Request",
                message=f"{request.user.username} has requested check-out. Balance: ${balance}. Requires inspection and approval."
            )

        AuditLog.objects.create(
            user=request.user,
            action='Confirm Check-out',
            description=f"Confirmed check-out request #{checkout_request.id}"
        )

        messages.success(request, "Check-out confirmed! Awaiting admin inspection and approval.")
        return redirect('checkout_status', request_id=checkout_request.id)

    # Get payment details for display
    tenant = checkout_request.tenant
    total_paid = Payment.objects.filter(
        tenant=tenant,
        proof_status='approved'
    ).aggregate(total=models.Sum('amount'))['total'] or Decimal('0.00')

    total_charges = Infraction.objects.filter(
        tenant=tenant
    ).aggregate(total=models.Sum('charge_amount'))['total'] or Decimal('0.00')

    context = {
        'checkout_request': checkout_request,
        'balance': balance,
        'total_paid': total_paid,
        'total_charges': total_charges,
        'refund_amount': checkout_request.refund_amount,
        'tenant': tenant
    }

    return render(request, 'core/confirm_checkout.html', context)


@login_required(login_url='login')
def checkout_status(request, request_id):
    """View check-out request status"""
    checkout_request = get_object_or_404(
        CheckOutRequest,
        id=request_id,
        tenant__user=request.user
    )
    balance = checkout_request.calculate_balance()

    return render(request, 'core/checkout_status.html', {
        'checkout_request': checkout_request,
        'balance': balance
    })


@login_required(login_url='login')
@user_passes_test(is_admin)
def admin_checkout_requests(request):
    """Admin view all pending check-out requests"""
    profile, _ = UserProfile.objects.get_or_create(user=request.user)

    if profile.role != 'admin':
        return redirect('dashboard')

    pending_requests = CheckOutRequest.objects.filter(
        status='pending_admin'
    ).select_related('tenant__user', 'room', 'room__section')

    return render(request, 'core/admin_checkout_requests.html', {
        'pending_requests': pending_requests,
        'profile': profile
    })


@login_required(login_url='login')
@user_passes_test(is_admin)
def admin_approve_checkout(request, request_id):
    """Admin approves check-out after room inspection"""
    profile, _ = UserProfile.objects.get_or_create(user=request.user)

    if profile.role != 'admin':
        return redirect('dashboard')

    checkout_request = get_object_or_404(CheckOutRequest, id=request_id)

    if request.method == 'POST':
        action = request.POST.get('action')

        if action == 'approve':
            room_condition = request.POST.get('room_condition', '')
            damages = request.POST.get('damages_noted', '')
            notes = request.POST.get('admin_notes', '')

            # Add damages as infractions if any
            if damages:
                damage_charge = request.POST.get('damage_charge', '0')
                if float(damage_charge) > 0:
                    Infraction.objects.create(
                        tenant=checkout_request.tenant,
                        title="Room Damage - Check-out",
                        description=damages,
                        charge_amount=Decimal(damage_charge)
                    )

            try:
                checkout_request.approve_by_admin(
                    request.user,
                    room_condition,
                    damages,
                    notes
                )

                # Notify tenant
                balance = checkout_request.final_balance
                refund = checkout_request.refund_amount

                if refund > 0:
                    message = f"Your check-out has been approved. You have a refund of ${refund}."
                elif balance > 0:
                    message = f"Your check-out has been approved. You have an outstanding balance of ${balance}."
                else:
                    message = "Your check-out has been approved. Your account is settled."

                Notification.objects.create(
                    user=checkout_request.tenant.user,
                    title="Check-out Approved",
                    message=message
                )

                AuditLog.objects.create(
                    user=request.user,
                    action='Approve Check-out',
                    description=f"Approved check-out request #{checkout_request.id} for {checkout_request.tenant.user.username}. Final balance: ${balance}"
                )

                # Send email
                from .emails import EmailManager
                EmailManager.send_checkout_approved(checkout_request)

                messages.success(request, f"Check-out approved for {checkout_request.tenant.user.username}")
            except ValueError as e:
                messages.error(request, str(e))

        elif action == 'reject':
            notes = request.POST.get('admin_notes', '')
            checkout_request.status = 'rejected'
            checkout_request.admin_notes = notes
            checkout_request.save()

            Notification.objects.create(
                user=checkout_request.tenant.user,
                title="Check-out Request Rejected",
                message=f"Your check-out request was rejected. Reason: {notes}"
            )

            AuditLog.objects.create(
                user=request.user,
                action='Reject Check-out',
                description=f"Rejected check-out request #{checkout_request.id} for {checkout_request.tenant.user.username}"
            )

            messages.warning(request, "Check-out request rejected.")

        return redirect('admin_checkout_requests')

    # Calculate balance for display
    balance = checkout_request.calculate_balance()

    return render(request, 'core/admin_approve_checkout.html', {
        'checkout_request': checkout_request,
        'balance': balance,
        'profile': profile
    })