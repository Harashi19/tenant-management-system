from django.contrib import admin, messages
from .models import *

@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'role', 'gender', 'phone', 'created_at')
    list_filter = ('role', 'gender', 'created_at')
    search_fields = ('user__username', 'user__email', 'phone')

@admin.register(Section)
class SectionAdmin(admin.ModelAdmin):
    list_display = ('name', 'gender', 'created_at')
    list_filter = ('gender',)

@admin.register(Room)
class RoomAdmin(admin.ModelAdmin):
    list_display = ('room_number', 'section', 'capacity', 'created_at')
    list_filter = ('section', 'created_at')
    search_fields = ('room_number',)


@admin.register(Application)
class ApplicationAdmin(admin.ModelAdmin):
    list_display = ('id', 'user', 'room', 'status', 'proof_status', 'created_at')
    list_filter = ('status', 'proof_status', 'created_at')
    search_fields = ('user__username', 'bed__room__room_number')
    readonly_fields = ('created_at', 'updated_at')

    def approve_applications(modeladmin, request, queryset):
        """Bulk approve applications"""
        updated = queryset.update(status='approved')
        modeladmin.message_user(request, f'{updated} applications approved.', messages.SUCCESS)

    def reject_applications(modeladmin, request, queryset):
        """Bulk reject applications"""
        updated = queryset.update(status='rejected')
        modeladmin.message_user(request, f'{updated} applications rejected.', messages.SUCCESS)

    def extend_proof_deadline(modeladmin, request, queryset):
        """Extend proof deadline by 7 days"""
        from django.utils import timezone
        from datetime import timedelta
        updated = queryset.update(proof_deadline=timezone.now() + timedelta(days=7))
        modeladmin.message_user(request, f'{updated} deadlines extended.', messages.SUCCESS)

    actions = [approve_applications, reject_applications, extend_proof_deadline]

    

@admin.register(Tenant)
class TenantAdmin(admin.ModelAdmin):
    list_display = ('user', 'room', 'monthly_rent', 'check_in_date', 'created_at')
    list_filter = ('check_in_date', 'created_at')
    search_fields = ('user__username', 'bed__room__room_number')

@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ('tenant', 'month', 'amount', 'proof_status', 'created_at')
    list_filter = ('proof_status', 'month', 'created_at')
    search_fields = ('tenant__user__username',)
    readonly_fields = ('created_at',)

    def approve_payments(modeladmin, request, queryset):
        """Bulk approve payment proofs"""
        from django.utils import timezone
        updated = queryset.update(proof_status='approved', approved_at=timezone.now())
        modeladmin.message_user(request, f'{updated} payments approved.', messages.SUCCESS)

    def reject_payments(modeladmin, request, queryset):
        """Bulk reject payment proofs"""
        updated = queryset.update(proof_status='rejected')
        modeladmin.message_user(request, f'{updated} payments rejected.', messages.SUCCESS)

    actions = [approve_payments, reject_payments]

@admin.register(Infraction)
class InfractionAdmin(admin.ModelAdmin):
    list_display = ('tenant', 'title', 'charge_amount', 'created_at')
    list_filter = ('created_at',)
    search_fields = ('tenant__user__username', 'title')

@admin.register(MaintenanceRequest)
class MaintenanceRequestAdmin(admin.ModelAdmin):
    list_display = ('tenant', 'title', 'status', 'assigned_to', 'created_at')
    list_filter = ('status', 'created_at')
    search_fields = ('tenant__user__username', 'title')

@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ('user', 'title', 'is_read', 'created_at')
    list_filter = ('is_read', 'created_at')
    search_fields = ('user__username', 'title')

@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ('user', 'action', 'created_at')
    list_filter = ('created_at',)
    search_fields = ('user__username', 'action')
    readonly_fields = ('created_at',)
