from django.urls import path, include
from rest_framework.routers import DefaultRouter
from . import views
from .api_views import (
    RoomViewSet, ApplicationViewSet,
    PaymentViewSet, TenantViewSet, api_login, api_logout, api_dashboard
)

# API Router
router = DefaultRouter()
router.register(r'rooms', RoomViewSet, basename='api-room')
router.register(r'applications', ApplicationViewSet, basename='api-application')
router.register(r'payments', PaymentViewSet, basename='api-payment')
router.register(r'tenants', TenantViewSet, basename='api-tenant')

# Web URLs
web_urlpatterns = [
    # Authentication
    path('register/', views.register, name='register'),
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),

    # Main Views
    path('', views.dashboard, name='dashboard'),
    path('rooms/', views.room_list, name='room_list'),
    path('apply/<int:room_id>/', views.apply_for_room, name='apply'),
    path('upload-proof/<int:app_id>/', views.upload_proof, name='upload_proof'),
    path('applications/', views.my_applications, name='applications'),
    path('applications/withdraw/<int:app_id>/', views.withdraw_application, name='withdraw_application'),

    # Admin Views
    path('administrator/applications/', views.admin_applications, name='admin_applications'),
    path('administrator/preapprove/<int:app_id>/', views.admin_preapprove_application, name='admin-preapprove'),
    path('administrator/finalapprove/<int:app_id>/', views.admin_finalapprove_application, name='admin-finalapprove'),
    path('administrator/reject/<int:app_id>/', views.reject_application, name='admin-reject'),
    path('admin/reverse/<int:app_id>/', views.reverse_rejection, name='reverse_rejection'),
    path('payments/upload-proof/<int:payment_id>/', views.upload_payment_proof, name='upload_payment_proof'),
    path('administrator/payments/review/<int:payment_id>/', views.review_payment_proof, name='review_payment_proof'),
    path('administrator/payments/edit/<int:payment_id>/', views.edit_payment_amount, name='edit_payment_amount'),
    path('administrator/rooms/', views.admin_room_list, name='admin_room_list'),
    path('dashboard/reports', views.admin_reports, name='admin_reports'),
    path('administrator/rooms/add/', views.admin_room_add, name='admin_room_add'),
    path('administator/rooms/<int:room_id>/edit/', views.admin_room_edit, name='admin_room_edit'),
    path('administrator/rooms/<int:room_id>/delete/', views.admin_room_delete, name='admin_room_delete'),
    path('administrator/rooms/<int:room_id>/assign/', views.admin_assign_tenant, name='admin_assign_tenant'),
    path('administrator/tenants/', views.admin_tenants_list, name='admin_tenants_list'),

    # Check-in URLs
    path('checkin/initiate/<int:tenant_id>/', views.initiate_checkin, name='initiate_checkin'),
    path('checkin/confirm/<int:request_id>/', views.confirm_checkin, name='confirm_checkin'),
    path('checkin/status/<int:request_id>/', views.checkin_status, name='checkin_status'),

    # Admin Check-in URLs
    path('administrator/checkin/requests/', views.admin_checkin_requests, name='admin_checkin_requests'),
    path('admininistrator/checkin/approve/<int:request_id>/', views.admin_approve_checkin, name='admin_approve_checkin'),

    # Check-out URLs
    path('checkout/initiate/', views.initiate_checkout, name='initiate_checkout'),
    path('checkout/confirm/<int:request_id>/', views.confirm_checkout, name='confirm_checkout'),
    path('checkout/status/<int:request_id>/', views.checkout_status, name='checkout_status'),

    # Admin Check-out URLs
    path('administrator/checkout/requests/', views.admin_checkout_requests, name='admin_checkout_requests'),
    path('administrator/checkout/approve/<int:request_id>/', views.admin_approve_checkout, name='admin_approve_checkout'),

    # Extended Dashboard

    # Tenant Views
    path('payments/', views.tenant_payments, name='payments'),
    path('maintenance/', views.maintenance_requests, name='maintenance_requests'),
    path('infractions/', views.infractions, name='infractions'),
    path('notifications/', views.notifications, name='notifications'),

    # User Settings
    path('password_change/', views.password_change_view, name='password_change'),
    path('2fa/setup/', views.setup_2fa, name='setup_2fa'),
    path('2fa/verify/', views.verify_2fa, name='verify_2fa'),
    path('2fa/disable/', views.disable_2fa, name='disable_2fa'),
]

# API URLs
api_urlpatterns = [
    path('api/', include(router.urls)),
    path('api/login/', api_login, name='api-login'),
    path('api/logout/', api_logout, name='api-logout'),
    path('api/dashboard/', api_dashboard, name='api-dashboard'),
]

# Combine all URLs
urlpatterns = web_urlpatterns + api_urlpatterns
