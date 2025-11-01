from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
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

            # Check if user already exists
            if User.objects.filter(username=username).exists():
                form.add_error('username', 'This username is already taken.')
                return render(request, 'core/register.html', {'form': form})

            # Create user
            user = User.objects.create_user(
                username=username,
                email=email,
                first_name=first_name,
                last_name=last_name,
                password=password
            )

            # Use get_or_create to avoid duplicate profiles
            profile, created = UserProfile.objects.get_or_create(
                user=user,
                defaults={'role': 'applicant', 'gender': gender}
            )

            # Login user and redirect
            login(request, user)
            return redirect('dashboard')
    else:
        form = UserRegistrationForm()

    return render(request, 'core/register.html', {'form': form})


def login_view(request):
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
            return render(request, 'core/login.html', {'error': 'Invalid credentials'})

    return render(request, 'core/login.html')


def logout_view(request):
    logout(request)
    return redirect('login')


@login_required(login_url='login')
def dashboard(request):
    user = request.user

    # Ensure user has profile
    profile, created = UserProfile.objects.get_or_create(user=user)

    context = {'profile': profile}

    if profile.role == 'applicant':
        applications = user.applications.all()
        context['applications'] = applications

    elif profile.role == 'tenant':
        try:
            tenant = Tenant.objects.get(user=user)
            payments = tenant.payments.all()
            infractions = tenant.infractions.all()
            maintenance = tenant.maintenance_requests.all()
            context.update({
                'tenant': tenant,
                'payments': payments,
                'infractions': infractions,
                'maintenance': maintenance,
            })
        except Tenant.DoesNotExist:
            context['error'] = 'Tenant profile not found'

    elif profile.role == 'admin':
        rooms = Room.objects.all()
        applications = Application.objects.all()
        payments = Payment.objects.all()
        users = User.objects.all()
        context.update({
            'rooms': rooms,
            'applications': applications,
            'payments': payments,
            'users': users,
        })

    return render(request, 'core/dashboard.html', context)


@login_required(login_url='login')
def room_list(request):
    profile, _ = UserProfile.objects.get_or_create(user=request.user)

    if profile.role == 'applicant':
        if profile.gender:
            try:
                section = Section.objects.get(gender=profile.gender)
                rooms = section.rooms.all()
            except Section.DoesNotExist:
                rooms = []
        else:
            rooms = []
    else:
        rooms = Room.objects.all()

    return render(request, 'core/room_list.html', {'rooms': rooms})


@login_required(login_url='login')
def apply_for_bed(request, bed_id):
    bed = get_object_or_404(Bed, id=bed_id)

    if bed.status != 'available':
        return redirect('room_list')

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

        return redirect('dashboard')

    return render(request, 'core/applicant_apply.html', {'bed': bed})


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
def admin_applications(request):
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    if profile.role != 'admin':
        return redirect('dashboard')

    applications = Application.objects.all()
    return render(request, 'core/admin_applications.html', {'applications': applications})


@login_required(login_url='login')
@require_POST
def approve_application(request, app_id):
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    if profile.role != 'admin':
        return JsonResponse({'error': 'Unauthorized'}, status=403)

    app = get_object_or_404(Application, id=app_id)
    app.status = 'approved'
    app.proof_deadline = timezone.now() + timedelta(days=7)
    app.save()

    AuditLog.objects.create(
        user=request.user,
        action='Approve Application',
        description=f"Approved application {app.id} for user {app.user.username}"
    )

    return JsonResponse({'success': True})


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