from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    clinic_follow_up_days = fields.Integer(related='company_id.clinic_follow_up_days', readonly=False)
    clinic_reminder_hours = fields.Integer(related='company_id.clinic_reminder_hours', readonly=False)
    clinic_booking_days_ahead = fields.Integer(related='company_id.clinic_booking_days_ahead', readonly=False)
    clinic_booking_auto_confirm = fields.Boolean(related='company_id.clinic_booking_auto_confirm', readonly=False)
    clinic_cancel_hours = fields.Integer(related='company_id.clinic_cancel_hours', readonly=False)
    clinic_auto_no_show = fields.Boolean(related='company_id.clinic_auto_no_show', readonly=False)
    clinic_simulation_mode = fields.Boolean(related='company_id.clinic_simulation_mode', readonly=False)
    clinic_tele_base_url = fields.Char(related='company_id.clinic_tele_base_url', readonly=False)
