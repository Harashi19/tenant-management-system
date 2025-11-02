from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone
from decimal import Decimal
from .encryption import *

GENDER_CHOICES = [('M', 'Male'), ('F', 'Female')]
ROLE_CHOICES = [('applicant', 'Applicant'), ('tenant', 'Tenant'), ('admin', 'Admin')]
STATUS_CHOICES = [
    ('available', 'Available'),
    ('reserved', 'Reserved'),
    ('occupied', 'Occupied'),
]
PROOF_STATUS_CHOICES = [
    ('pending', 'Pending'),
    ('approved', 'Approved'),
    ('rejected', 'Rejected'),
]
APP_STATUS_CHOICES = [
    ('pending', 'Pending'),  # New application, awaiting initial admin review
    ('pre-approved', 'Pre-Approved'),
    # First admin approval granted, waiting for e.g. proof, payment, or further checks
    ('final-approved', 'Final Approved'),  # Final approval - ready for check-in/tenant creation
    ('rejected', 'Rejected'),  # Rejected at any step
    ('withdrawn', 'Withdrawn'),
]


class UserProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='applicant')
    gender = models.CharField(max_length=1, choices=GENDER_CHOICES, null=True, blank=True)
    phone = models.CharField(max_length=15, blank=True)
    id_number = models.CharField(max_length=50, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    two_factor_enabled = models.BooleanField(default=False)
    two_factor_secret = models.CharField(max_length=32, blank=True)
    backup_codes = models.TextField(blank=True)  # JSON list

    def __str__(self):
        return f"{self.user.username} - {self.role}"


class Section(models.Model):
    name = models.CharField(max_length=50)
    gender = models.CharField(max_length=1, choices=GENDER_CHOICES)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.name} ({self.get_gender_display()})"


class Room(models.Model):
    section = models.ForeignKey(Section, on_delete=models.CASCADE, related_name='rooms')
    room_number = models.CharField(max_length=50)
    capacity = models.IntegerField(default=2)
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def current_occupancy(self):
        active_statuses = ['pending', 'pre-approved', 'final-approved']
        app_count = self.applications.filter(status__in=active_statuses).count()
        tenant_count = self.tenants.count()
        return app_count + tenant_count

    @property
    def available_slots(self):
        # No parentheses after self.current_occupancy!
        return self.capacity - self.current_occupancy

    def __str__(self):
        return f"Room {self.room_number}"


class Application(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='applications')
    room = models.ForeignKey(Room, on_delete=models.CASCADE, related_name='applications')
    status = models.CharField(
        max_length=20,
        choices=APP_STATUS_CHOICES,
        default='pending'
    )
    proof_status = models.CharField(max_length=20, choices=PROOF_STATUS_CHOICES, default='pending')
    proof_file = models.FileField(upload_to='proofs/', null=True, blank=True)
    proof_deadline = models.DateTimeField(null=True, blank=True)
    unreserve_countdown = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    proof_file_encrypted = models.BooleanField(default=True)
    proof_file_hash = models.CharField(max_length=64, blank=True)

    def save(self, *args, **kwargs):
        if self.proof_file and not self.proof_file_hash:
            content = self.proof_file.read()
            encrypted_content = DocumentEncryption.encrypt_file(content)
            file_hash = DocumentEncryption.hash_file(content)
            self.proof_file_encrypted = True
            self.proof_file_hash = file_hash
            self.proof_file.seek(0)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"App #{self.id} - {self.user.username}"


class Tenant(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    room = models.ForeignKey(Room, on_delete=models.SET_NULL, null=True, related_name='tenants')
    check_in_date = models.DateField(null=True, blank=True)
    check_out_date = models.DateField(null=True, blank=True)
    down_payment = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    monthly_rent = models.DecimalField(max_digits=10, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    def get_payment_status(self):
        """Check if tenant is up to date with payments"""
        if not self.check_in_date:
            return 'not_checked_in'

        from dateutil.relativedelta import relativedelta

        # Calculate months since check-in
        today = timezone.now().date()
        months_since_checkin = ((today.year - self.check_in_date.year) * 12 +
                                today.month - self.check_in_date.month)

        # Count approved payments
        approved_payments = Payment.objects.filter(
            tenant=self,
            proof_status='approved'
        ).count()

        if approved_payments >= months_since_checkin:
            return 'up_to_date'
        elif approved_payments >= months_since_checkin - 1:
            return 'current_month_pending'
        else:
            return 'overdue'

    def get_total_balance(self):
        """Calculate current balance"""
        total_paid = Payment.objects.filter(
            tenant=self,
            proof_status='approved'
        ).aggregate(total=models.Sum('amount'))['total'] or Decimal('0.00')

        total_charges = Infraction.objects.filter(
            tenant=self
        ).aggregate(total=models.Sum('charge_amount'))['total'] or Decimal('0.00')

        # Calculate expected payments
        if self.check_in_date:
            from dateutil.relativedelta import relativedelta
            today = timezone.now().date()
            months_since_checkin = ((today.year - self.check_in_date.year) * 12 +
                                    today.month - self.check_in_date.month) + 1
            expected_payment = self.monthly_rent * Decimal(months_since_checkin)
        else:
            expected_payment = Decimal('0.00')

        balance = expected_payment + total_charges - total_paid - self.down_payment
        return balance

    @property
    def is_checked_in(self):
        """Check if tenant is currently checked in"""
        return (self.check_in_date is not None and
                (self.check_out_date is None or self.check_out_date > timezone.now().date()))


    def __str__(self):
        return f"{self.user.username} - {self.bed}"


class Payment(models.Model):
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name='payments')
    month = models.DateField()
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    proof_file = models.FileField(upload_to='payment_proofs/')
    proof_status = models.CharField(max_length=20, choices=PROOF_STATUS_CHOICES, default='pending')
    created_at = models.DateTimeField(auto_now_add=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    proof_file_encrypted = models.BooleanField(default=True)
    proof_file_hash = models.CharField(max_length=64, blank=True)

    def save(self, *args, **kwargs):
        if self.proof_file and not self.proof_file_hash:
            content = self.proof_file.read()
            encrypted_content = DocumentEncryption.encrypt_file(content)
            file_hash = DocumentEncryption.hash_file(content)
            self.proof_file_encrypted = True
            self.proof_file_hash = file_hash
            self.proof_file.seek(0)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Payment - {self.tenant.user.username} - {self.month}"


class Infraction(models.Model):
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name='infractions')
    title = models.CharField(max_length=100)
    description = models.TextField()
    charge_amount = models.DecimalField(max_digits=10, decimal_places=2)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.title} - {self.tenant.user.username}"


class MaintenanceRequest(models.Model):
    STATUS = [('open', 'Open'), ('assigned', 'Assigned'), ('resolved', 'Resolved')]
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name='maintenance_requests')
    title = models.CharField(max_length=100)
    description = models.TextField()
    status = models.CharField(max_length=20, choices=STATUS, default='open')
    assigned_to = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.title} - {self.status}"


class Notification(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='notifications')
    title = models.CharField(max_length=100)
    message = models.TextField()
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.title} - {self.user.username}"


class AuditLog(models.Model):
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    action = models.CharField(max_length=255)
    description = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.action} - {self.created_at}"


class CheckInRequest(models.Model):
    """Tenant initiates check-in request after final approval"""
    STATUS_CHOICES = [
        ('pending_tenant', 'Pending Tenant Confirmation'),
        ('pending_admin', 'Pending Admin Approval'),
        ('approved', 'Approved - Checked In'),
        ('rejected', 'Rejected'),
        ('cancelled', 'Cancelled'),
    ]

    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='checkin_requests')
    room = models.ForeignKey('Room', on_delete=models.CASCADE)

    # Dates
    requested_checkin_date = models.DateField()
    actual_checkin_date = models.DateField(null=True, blank=True)

    # Status tracking
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending_tenant')

    # Tenant confirmation
    tenant_confirmed = models.BooleanField(default=False)
    tenant_confirmed_at = models.DateTimeField(null=True, blank=True)
    tenant_signature = models.CharField(max_length=255, blank=True)  # Digital signature/confirmation

    # Admin approval
    admin_approved = models.BooleanField(default=False)
    admin_approved_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True,
                                          related_name='checkins_approved')
    admin_approved_at = models.DateTimeField(null=True, blank=True)
    admin_notes = models.TextField(blank=True)

    # Documents
    id_document = models.FileField(upload_to='checkin_docs/', null=True, blank=True)
    contract_signed = models.FileField(upload_to='contracts/', null=True, blank=True)

    # Financial
    down_payment_confirmed = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Check-in Request: {self.tenant.user.username} - {self.status}"

    def approve_by_tenant(self):
        """Tenant confirms they want to check in"""
        self.tenant_confirmed = True
        self.tenant_confirmed_at = timezone.now()
        self.status = 'pending_admin'
        self.save()

    def approve_by_admin(self, admin_user, notes=''):
        """Admin approves check-in"""
        if not self.tenant_confirmed:
            raise ValueError("Tenant must confirm before admin approval")

        self.admin_approved = True
        self.admin_approved_by = admin_user
        self.admin_approved_at = timezone.now()
        self.admin_notes = notes
        self.status = 'approved'
        self.actual_checkin_date = timezone.now().date()

        # Update tenant record
        self.tenant.check_in_date = self.actual_checkin_date
        self.tenant.save()

        # Create first payment record for the check-in month
        from dateutil.relativedelta import relativedelta
        Payment.objects.create(
            tenant=self.tenant,
            month=self.actual_checkin_date,
            amount=self.tenant.monthly_rent,
            proof_status='pending'
        )

        self.save()


class CheckOutRequest(models.Model):
    """Tenant initiates check-out request"""
    STATUS_CHOICES = [
        ('pending_tenant', 'Pending Tenant Confirmation'),
        ('pending_admin', 'Pending Admin Approval'),
        ('approved', 'Approved - Checked Out'),
        ('rejected', 'Rejected'),
        ('cancelled', 'Cancelled'),
    ]

    CHECKOUT_TYPE_CHOICES = [
        ('normal', 'Normal Check-out'),
        ('early', 'Early Check-out'),
        ('emergency', 'Emergency Check-out'),
    ]

    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='checkout_requests')
    room = models.ForeignKey('Room', on_delete=models.CASCADE)

    # Dates
    requested_checkout_date = models.DateField()
    actual_checkout_date = models.DateField(null=True, blank=True)
    checkout_type = models.CharField(max_length=20, choices=CHECKOUT_TYPE_CHOICES, default='normal')

    # Status tracking
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending_tenant')

    # Tenant confirmation
    tenant_confirmed = models.BooleanField(default=False)
    tenant_confirmed_at = models.DateTimeField(null=True, blank=True)
    tenant_reason = models.TextField(blank=True)

    # Admin approval
    admin_approved = models.BooleanField(default=False)
    admin_approved_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True,
                                          related_name='checkouts_approved')
    admin_approved_at = models.DateTimeField(null=True, blank=True)
    admin_notes = models.TextField(blank=True)

    # Room inspection
    room_inspected = models.BooleanField(default=False)
    room_condition = models.TextField(blank=True)
    damages_noted = models.TextField(blank=True)

    # Financial settlement
    final_balance = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    balance_settled = models.BooleanField(default=False)
    refund_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Check-out Request: {self.tenant.user.username} - {self.status}"

    def calculate_balance(self):
        """Calculate final balance including prorated rent and charges"""
        from dateutil.relativedelta import relativedelta
        from datetime import datetime

        tenant = self.tenant
        checkout_date = self.requested_checkout_date
        checkin_date = tenant.check_in_date

        if not checkin_date:
            return Decimal('0.00')

        # Get all payments made
        total_paid = Payment.objects.filter(
            tenant=tenant,
            proof_status='approved'
        ).aggregate(total=models.Sum('amount'))['total'] or Decimal('0.00')

        # Calculate total rent owed up to checkout date
        months_stayed = 0
        current_date = checkin_date
        while current_date <= checkout_date:
            months_stayed += 1
            current_date = current_date + relativedelta(months=1)

        # Calculate prorated rent for partial month
        days_in_checkout_month = (checkout_date.replace(day=1) + relativedelta(months=1) - relativedelta(days=1)).day
        days_used = checkout_date.day
        prorate_factor = Decimal(days_used) / Decimal(days_in_checkout_month)

        total_rent_owed = (Decimal(months_stayed - 1) * tenant.monthly_rent) + (tenant.monthly_rent * prorate_factor)

        # Add infractions/charges
        total_charges = Infraction.objects.filter(
            tenant=tenant
        ).aggregate(total=models.Sum('charge_amount'))['total'] or Decimal('0.00')

        # Calculate balance
        balance = total_rent_owed + total_charges - total_paid

        # Subtract down payment if applicable
        if tenant.down_payment > 0:
            balance -= tenant.down_payment

        self.final_balance = balance

        # If balance is negative, that's the refund amount
        if balance < 0:
            self.refund_amount = abs(balance)
            self.final_balance = Decimal('0.00')
        else:
            self.refund_amount = Decimal('0.00')

        self.save()
        return balance

    def approve_by_tenant(self, reason=''):
        """Tenant confirms check-out request"""
        self.tenant_confirmed = True
        self.tenant_confirmed_at = timezone.now()
        self.tenant_reason = reason
        self.status = 'pending_admin'
        self.save()

    def approve_by_admin(self, admin_user, room_condition='', damages='', notes=''):
        """Admin approves check-out after inspection"""
        if not self.tenant_confirmed:
            raise ValueError("Tenant must confirm before admin approval")

        self.admin_approved = True
        self.admin_approved_by = admin_user
        self.admin_approved_at = timezone.now()
        self.room_inspected = True
        self.room_condition = room_condition
        self.damages_noted = damages
        self.admin_notes = notes
        self.status = 'approved'
        self.actual_checkout_date = timezone.now().date()

        # Calculate final balance
        self.calculate_balance()

        # Update tenant record
        self.tenant.check_out_date = self.actual_checkout_date
        self.tenant.save()

        # Free up the room slot
        # The room is automatically freed when tenant has check_out_date set

        self.save()


