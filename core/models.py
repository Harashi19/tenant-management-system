
from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone
from datetime import timedelta
from django.db.models.signals import post_save
from django.dispatch import receiver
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
    ('pending', 'Pending'),            # New application, awaiting initial admin review
    ('pre-approved', 'Pre-Approved'),  # First admin approval granted, waiting for e.g. proof, payment, or further checks
    ('final-approved', 'Final Approved'), # Final approval - ready for check-in/tenant creation
    ('rejected', 'Rejected'),          # Rejected at any step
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

    def __str__(self):
        return f"Room {self.room_number}"

class Bed(models.Model):
    room = models.ForeignKey(Room, on_delete=models.CASCADE, related_name='beds')
    bed_number = models.CharField(max_length=50)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='available')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.room.room_number} - Bed {self.bed_number}"

class Application(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='applications')
    bed = models.ForeignKey(Bed, on_delete=models.CASCADE, related_name='applications')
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
    bed = models.ForeignKey(Bed, on_delete=models.SET_NULL, null=True, related_name='tenant')
    check_in_date = models.DateField(null=True, blank=True)
    check_out_date = models.DateField(null=True, blank=True)
    down_payment = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    monthly_rent = models.DecimalField(max_digits=10, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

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
