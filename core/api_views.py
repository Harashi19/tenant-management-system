from rest_framework import viewsets, status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.authtoken.models import Token
from django.contrib.auth import authenticate
from .models import *
from .serializers import *


class RoomViewSet(viewsets.ReadOnlyModelViewSet):
    """API endpoint for rooms - GET only"""
    queryset = Room.objects.all()
    serializer_class = RoomSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        profile, _ = UserProfile.objects.get_or_create(user=user)

        # Applicants only see their section
        if profile.role == 'applicant' and profile.gender:
            try:
                section = Section.objects.get(gender=profile.gender)
                return section.rooms.all()
            except Section.DoesNotExist:
                return Room.objects.none()

        return Room.objects.all()


class BedViewSet(viewsets.ReadOnlyModelViewSet):
    """API endpoint for beds"""
    queryset = Bed.objects.all()
    serializer_class = BedSerializer
    permission_classes = [IsAuthenticated]


class ApplicationViewSet(viewsets.ModelViewSet):
    """API endpoint for applications"""
    serializer_class = ApplicationSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        profile, _ = UserProfile.objects.get_or_create(user=user)

        if profile.role == 'applicant':
            return Application.objects.filter(user=user)
        elif profile.role == 'admin':
            return Application.objects.all()

        return Application.objects.none()

    def create(self, request, *args, **kwargs):
        """Create new application"""
        bed_id = request.data.get('bed_id')
        try:
            bed = Bed.objects.get(id=bed_id, status='available')
            app = Application.objects.create(
                user=request.user,
                bed=bed,
                status='pending'
            )
            bed.status = 'reserved'
            bed.save()
            return Response(ApplicationSerializer(app).data, status=status.HTTP_201_CREATED)
        except Bed.DoesNotExist:
            return Response({'error': 'Bed not available'}, status=status.HTTP_400_BAD_REQUEST)


class PaymentViewSet(viewsets.ReadOnlyModelViewSet):
    """API endpoint for payments"""
    serializer_class = PaymentSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        profile, _ = UserProfile.objects.get_or_create(user=user)

        if profile.role == 'tenant':
            try:
                tenant = Tenant.objects.get(user=user)
                return tenant.payments.all()
            except Tenant.DoesNotExist:
                return Payment.objects.none()
        elif profile.role == 'admin':
            return Payment.objects.all()

        return Payment.objects.none()


class TenantViewSet(viewsets.ReadOnlyModelViewSet):
    """API endpoint for tenant info"""
    serializer_class = TenantSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        profile, _ = UserProfile.objects.get_or_create(user=user)

        if profile.role == 'tenant':
            return Tenant.objects.filter(user=user)
        elif profile.role == 'admin':
            return Tenant.objects.all()

        return Tenant.objects.none()


@api_view(['POST'])
def api_login(request):
    """API login endpoint - returns token"""
    username = request.data.get('username')
    password = request.data.get('password')

    user = authenticate(username=username, password=password)
    if user:
        token, created = Token.objects.get_or_create(user=user)
        profile, _ = UserProfile.objects.get_or_create(user=user)
        return Response({
            'token': token.key,
            'user_id': user.id,
            'username': user.username,
            'role': profile.role,
            'email': user.email
        })

    return Response({'error': 'Invalid credentials'}, status=status.HTTP_401_UNAUTHORIZED)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def api_logout(request):
    """API logout endpoint - deletes token"""
    request.user.auth_token.delete()
    return Response({'success': 'Logged out'})


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def api_dashboard(request):
    """API dashboard with user info and stats"""
    user = request.user
    profile, _ = UserProfile.objects.get_or_create(user=user)

    data = {
        'user': {
            'id': user.id,
            'username': user.username,
            'email': user.email,
            'full_name': user.get_full_name()
        },
        'profile': {
            'role': profile.role,
            'gender': profile.get_gender_display() if profile.gender else None,
            'phone': profile.phone
        }
    }

    if profile.role == 'tenant':
        try:
            tenant = Tenant.objects.get(user=user)
            data['tenant'] = {
                'monthly_rent': str(tenant.monthly_rent),
                'check_in': tenant.check_in_date.isoformat() if tenant.check_in_date else None,
                'bed': f"{tenant.bed.room.room_number}-{tenant.bed.bed_number}" if tenant.bed else None
            }
        except Tenant.DoesNotExist:
            pass

    return Response(data)