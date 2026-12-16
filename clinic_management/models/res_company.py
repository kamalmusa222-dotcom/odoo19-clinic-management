from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    clinic_follow_up_days = fields.Integer(
        string='Follow-up Window (days)', default=14,
        help='A new visit to the same doctor within this window is booked as a follow-up.')
    clinic_reminder_hours = fields.Integer(string='Reminder (hours before)', default=24)
    clinic_booking_days_ahead = fields.Integer(string='Online Booking Horizon (days)', default=30)
    clinic_booking_auto_confirm = fields.Boolean(string='Auto-confirm Online Bookings', default=True)
    clinic_cancel_hours = fields.Integer(
        string='Portal Cancellation Limit (hours)', default=2,
        help='Patients can cancel from the portal up to this many hours before the appointment.')
    clinic_auto_no_show = fields.Boolean(string='Mark No-shows Automatically', default=True)
    clinic_simulation_mode = fields.Boolean(string='NPHIES / Seha Simulation', default=True)
    clinic_tele_base_url = fields.Char(string='Video Meeting Base URL', default='https://meet.jit.si/')
