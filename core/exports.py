import csv
from io import BytesIO
from reportlab.lib.pagesizes import letter, A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, PageBreak
from reportlab.lib import colors
from django.http import HttpResponse
from datetime import datetime


class ExportManager:
    """Manages CSV and PDF exports for various data"""

    @staticmethod
    def export_applications_csv(applications, response=None):
        """Export applications to CSV"""
        if response is None:
            response = HttpResponse(content_type='text/csv')
            response['Content-Disposition'] = 'attachment; filename="applications.csv"'

        writer = csv.writer(response)
        writer.writerow(['ID', 'Username', 'Email', 'Bed', 'Room', 'Status', 'Proof Status', 'Created', 'Deadline'])

        for app in applications:
            writer.writerow([
                app.id,
                app.user.username,
                app.user.email,
                app.room.bed_number,
                app.room.room.room_number,
                app.status,
                app.proof_status,
                app.created_at.strftime('%Y-%m-%d %H:%M'),
                app.proof_deadline.strftime('%Y-%m-%d') if app.proof_deadline else 'N/A'
            ])

        return response

    @staticmethod
    def export_payments_csv(payments, response=None):
        """Export payments to CSV"""
        if response is None:
            response = HttpResponse(content_type='text/csv')
            response['Content-Disposition'] = 'attachment; filename="payments.csv"'

        writer = csv.writer(response)
        writer.writerow(['Tenant', 'Month', 'Amount', 'Status', 'Approved Date', 'Created'])

        for payment in payments:
            writer.writerow([
                payment.tenant.user.username,
                payment.month.strftime('%Y-%m'),
                f"${payment.amount}",
                payment.proof_status,
                payment.approved_at.strftime('%Y-%m-%d') if payment.approved_at else 'N/A',
                payment.created_at.strftime('%Y-%m-%d %H:%M')
            ])

        return response

    @staticmethod
    def export_tenants_csv(tenants, response=None):
        """Export tenants to CSV"""
        if response is None:
            response = HttpResponse(content_type='text/csv')
            response['Content-Disposition'] = 'attachment; filename="tenants.csv"'

        writer = csv.writer(response)
        writer.writerow(['Username', 'Email', 'Room', 'Bed', 'Monthly Rent', 'Check-in', 'Check-out'])

        for tenant in tenants:
            writer.writerow([
                tenant.user.username,
                tenant.user.email,
                tenant.room.room.room_number if tenant.room else 'N/A',
                tenant.room.bed_number if tenant.room else 'N/A',
                f"${tenant.monthly_rent}",
                tenant.check_in_date.strftime('%Y-%m-%d') if tenant.check_in_date else 'N/A',
                tenant.check_out_date.strftime('%Y-%m-%d') if tenant.check_out_date else 'N/A'
            ])

        return response

    @staticmethod
    def export_occupancy_csv(rooms, response=None):
        """Export occupancy report to CSV"""
        if response is None:
            response = HttpResponse(content_type='text/csv')
            response['Content-Disposition'] = 'attachment; filename="occupancy.csv"'

        writer = csv.writer(response)
        writer.writerow(['Room', 'Section', 'Available', 'Reserved', 'Occupied', 'Total'])

        for room in rooms:
            beds = room.beds.all()
            available = beds.filter(status='available').count()
            reserved = beds.filter(status='reserved').count()
            occupied = beds.filter(status='occupied').count()
            total = beds.count()

            writer.writerow([
                room.room_number,
                room.section.name,
                available,
                reserved,
                occupied,
                total
            ])

        return response

    @staticmethod
    def export_applications_pdf(applications):
        """Export applications to PDF"""
        response = HttpResponse(content_type='application/pdf')
        response['Content-Disposition'] = 'attachment; filename="applications.pdf"'

        doc = SimpleDocTemplate(response, pagesize=letter)
        elements = []
        styles = getSampleStyleSheet()

        title = Paragraph("Applications Report", styles['Title'])
        elements.append(title)
        elements.append(Spacer(1, 0.2 * inch))

        date_str = datetime.now().strftime('%Y-%m-%d %H:%M')
        elements.append(Paragraph(f"Generated: {date_str}", styles['Normal']))
        elements.append(Spacer(1, 0.3 * inch))

        data = [['ID', 'User', 'Bed', 'Status', 'Proof Status', 'Deadline']]
        for app in applications:
            data.append([
                str(app.id),
                app.user.username,
                f"{app.room.room.room_number}-{app.room.bed_number}",
                app.status,
                app.proof_status,
                app.proof_deadline.strftime('%Y-%m-%d') if app.proof_deadline else 'N/A'
            ])

        table = Table(data, colWidths=[0.8 * inch, 1.2 * inch, 1 * inch, 1 * inch, 1.2 * inch, 1.2 * inch])
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 10),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
            ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
            ('GRID', (0, 0), (-1, -1), 1, colors.black)
        ]))

        elements.append(table)
        doc.build(elements)

        return response

    @staticmethod
    def export_occupancy_pdf(rooms):
        """Export occupancy report to PDF"""
        response = HttpResponse(content_type='application/pdf')
        response['Content-Disposition'] = 'attachment; filename="occupancy_report.pdf"'

        doc = SimpleDocTemplate(response, pagesize=letter)
        elements = []
        styles = getSampleStyleSheet()

        title = Paragraph("Occupancy Report", styles['Title'])
        elements.append(title)
        elements.append(Spacer(1, 0.2 * inch))

        date_str = datetime.now().strftime('%Y-%m-%d %H:%M')
        elements.append(Paragraph(f"Generated: {date_str}", styles['Normal']))
        elements.append(Spacer(1, 0.3 * inch))

        data = [['Room', 'Section', 'Available', 'Reserved', 'Occupied', 'Total', 'Occupancy %']]
        total_available = 0
        total_reserved = 0
        total_occupied = 0
        total_beds = 0

        for room in rooms:
            beds = room.beds.all()
            available = beds.filter(status='available').count()
            reserved = beds.filter(status='reserved').count()
            occupied = beds.filter(status='occupied').count()
            total = beds.count()
            occupancy_pct = (occupied / total * 100) if total > 0 else 0

            total_available += available
            total_reserved += reserved
            total_occupied += occupied
            total_beds += total

            data.append([
                room.room_number,
                room.section.name,
                str(available),
                str(reserved),
                str(occupied),
                str(total),
                f"{occupancy_pct:.1f}%"
            ])

        # Add totals row
        total_occupancy = (total_occupied / total_beds * 100) if total_beds > 0 else 0
        data.append([
            'TOTAL',
            '',
            str(total_available),
            str(total_reserved),
            str(total_occupied),
            str(total_beds),
            f"{total_occupancy:.1f}%"
        ])

        table = Table(data, colWidths=[1 * inch, 1.2 * inch, 1 * inch, 1 * inch, 1 * inch, 0.8 * inch, 1 * inch])
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 10),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
            ('BACKGROUND', (0, 1), (-1, -2), colors.beige),
            ('BACKGROUND', (0, -1), (-1, -1), colors.lightgrey),
            ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'),
            ('GRID', (0, 0), (-1, -1), 1, colors.black)
        ]))

        elements.append(table)
        doc.build(elements)

        return response
