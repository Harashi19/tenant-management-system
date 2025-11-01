from django.urls import path, include
from rest_framework.routers import DefaultRouter
from . import views
from .api_views import (
    RoomViewSet, BedViewSet, ApplicationViewSet,
    PaymentViewSet, TenantViewSet, api_login, api_logout, api_dashboard
)

# API Router
router = DefaultRouter()
router.register(r'rooms', RoomViewSet, basename='api-room')
router.register(r'beds', BedViewSet, basename='api-bed')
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
    path('apply/<int:bed_id>/', views.apply_for_bed, name='apply'),
    path('upload-proof/<int:app_id>/', views.upload_proof, name='upload_proof'),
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



    path('administrator/reports/', views.admin_reports, name='admin_reports'),
    path('administrator/export/', views.export_data, name='export_data'),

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