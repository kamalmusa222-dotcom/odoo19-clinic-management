import uuid

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError


class ClinicCertificate(models.Model):
    _name = 'clinic.certificate'
    _description = 'Sick Leave / Medical Report'
    _inherit = ['mail.thread']
    _order = 'date desc, id desc'

    name = fields.Char(string='Reference', default='/', copy=False, readonly=True, index='trigram')
    certificate_type = fields.Selection([
        ('sick_leave', 'Sick Leave'),
        ('medical_report', 'Medical Report'),
        ('fitness', 'Fitness Certificate'),
        ('attendance', 'Visit Attendance'),
    ], default='sick_leave', required=True, string='Type')
    encounter_id = fields.Many2one('clinic.encounter', string='Visit', index=True, ondelete='set null')
    patient_id = fields.Many2one('clinic.patient', required=True, index=True, tracking=True)
    partner_id = fields.Many2one(related='patient_id.partner_id', store=True)
    doctor_id = fields.Many2one('clinic.doctor', required=True)
    doctor_user_id = fields.Many2one(related='doctor_id.user_id', store=True)
    date = fields.Date(default=fields.Date.context_today, required=True)
    date_from = fields.Date(default=fields.Date.context_today)
    date_to = fields.Date(default=fields.Date.context_today)
    days = fields.Integer(compute='_compute_days', store=True)
    employer = fields.Char(string='Employer / School')
    diagnosis = fields.Char(compute='_compute_diagnosis', store=True, readonly=False)
    content = fields.Html(string='Report Text')
    state = fields.Selection([('draft', 'Draft'), ('issued', 'Issued'), ('cancel', 'Cancelled')],
                             default='draft', required=True, tracking=True, copy=False)
    seha_ref = fields.Char(string='Seha Leave No.', copy=False, readonly=True, tracking=True)
    verify_token = fields.Char(copy=False, readonly=True, index=True)
    verify_url = fields.Char(compute='_compute_verify_url')
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                vals['name'] = self.env['ir.sequence'].next_by_code('clinic.certificate') or '/'
            vals.setdefault('verify_token', uuid.uuid4().hex)
        return super().create(vals_list)

    @api.depends('date_from', 'date_to', 'certificate_type')
    def _compute_days(self):
        for cert in self:
            if cert.certificate_type == 'sick_leave' and cert.date_from and cert.date_to:
                cert.days = (cert.date_to - cert.date_from).days + 1
            else:
                cert.days = 0

    @api.depends('encounter_id')
    def _compute_diagnosis(self):
        for cert in self:
            if cert.encounter_id and not cert.diagnosis:
                cert.diagnosis = ', '.join(cert.encounter_id.sudo().diagnosis_ids.icd_id.mapped('display_name')) \
                    or False

    def _compute_verify_url(self):
        base = self.get_base_url() if self else ''
        for cert in self:
            cert.verify_url = f'{base}/clinic/verify/certificate/{cert.verify_token}' if cert.verify_token else False

    @api.constrains('date_from', 'date_to', 'certificate_type')
    def _check_dates(self):
        for cert in self.filtered(lambda c: c.certificate_type == 'sick_leave'):
            if not (cert.date_from and cert.date_to):
                raise ValidationError(self.env._('A sick leave needs a start and an end date.'))
            if cert.date_to < cert.date_from:
                raise ValidationError(self.env._('The sick leave ends before it starts.'))

    def action_issue(self):
        _ = self.env._
        for cert in self:
            if cert.state != 'draft':
                continue
            vals = {'state': 'issued'}
            if cert.certificate_type == 'sick_leave' and cert.company_id.clinic_simulation_mode:
                vals['seha_ref'] = f'PSL{cert.date.strftime("%y%m%d")}{cert.id:05d}'
            cert.write(vals)
            if vals.get('seha_ref'):
                cert.message_post(body=_('Sick leave registered with Seha (simulation): %s', vals['seha_ref']))
        return True

    def action_cancel(self):
        self.write({'state': 'cancel'})
        return True

    def action_draft(self):
        for cert in self:
            if cert.seha_ref:
                raise UserError(self.env._('A leave registered with Seha cannot go back to draft; cancel it.'))
        self.write({'state': 'draft'})
        return True

    def action_print(self):
        return self.env.ref('clinic_management.action_report_clinic_certificate').report_action(self)
