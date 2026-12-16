import uuid

from odoo import api, fields, models
from odoo.exceptions import UserError

FREQUENCIES = [
    ('once', 'Once daily'), ('twice', 'Twice daily'), ('three', '3 times daily'), ('four', '4 times daily'),
    ('q4h', 'Every 4 hours'), ('q6h', 'Every 6 hours'), ('q8h', 'Every 8 hours'),
    ('bedtime', 'At bedtime'), ('prn', 'When needed'), ('weekly', 'Once weekly'), ('other', 'Other'),
]
DOSES_PER_DAY = {'once': 1, 'twice': 2, 'three': 3, 'four': 4, 'q4h': 6, 'q6h': 4, 'q8h': 3, 'bedtime': 1}


class ClinicPrescription(models.Model):
    _name = 'clinic.prescription'
    _description = 'Medical Prescription'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'

    name = fields.Char(string='Reference', default='/', copy=False, readonly=True, index='trigram')
    encounter_id = fields.Many2one('clinic.encounter', string='Visit', index=True, ondelete='set null')
    patient_id = fields.Many2one('clinic.patient', required=True, index=True, tracking=True)
    partner_id = fields.Many2one(related='patient_id.partner_id', store=True)
    doctor_id = fields.Many2one('clinic.doctor', required=True, tracking=True)
    doctor_user_id = fields.Many2one(related='doctor_id.user_id', store=True)
    date = fields.Datetime(default=fields.Datetime.now, required=True)
    diagnosis = fields.Char(compute='_compute_diagnosis', store=True, readonly=False)
    line_ids = fields.One2many('clinic.prescription.line', 'prescription_id', string='Medicines', copy=True)
    allergy_warning = fields.Text(compute='_compute_allergy_warning')
    allergy_override = fields.Char(string='Allergy Override Reason', tracking=True)
    notes = fields.Text(string='Instructions for the Patient')
    state = fields.Selection([('draft', 'Draft'), ('confirmed', 'Issued'), ('cancel', 'Cancelled')],
                             default='draft', required=True, tracking=True, copy=False)
    verify_token = fields.Char(copy=False, readonly=True, index=True)
    verify_url = fields.Char(compute='_compute_verify_url')
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                vals['name'] = self.env['ir.sequence'].next_by_code('clinic.prescription') or '/'
            vals.setdefault('verify_token', uuid.uuid4().hex)
        return super().create(vals_list)

    @api.depends('encounter_id')
    def _compute_diagnosis(self):
        for rx in self:
            if rx.encounter_id and not rx.diagnosis:
                rx.diagnosis = ', '.join(rx.encounter_id.sudo().diagnosis_ids.icd_id.mapped('display_name')) \
                    or False

    def _compute_verify_url(self):
        base = self.get_base_url() if self else ''
        for rx in self:
            rx.verify_url = f'{base}/clinic/verify/prescription/{rx.verify_token}' if rx.verify_token else False

    @api.depends('line_ids.allergy_warning')
    def _compute_allergy_warning(self):
        for rx in self:
            rx.allergy_warning = '\n'.join(w for w in rx.line_ids.mapped('allergy_warning') if w) or False

    def action_confirm(self):
        _ = self.env._
        for rx in self:
            if not rx.line_ids:
                raise UserError(_('Add at least one medicine to %s.', rx.name))
            if rx.allergy_warning and not rx.allergy_override:
                raise UserError(_('%(ref)s has allergy alerts:\n%(alerts)s\n\nChange the medicine or fill in the '
                                  'override reason.', ref=rx.name, alerts=rx.allergy_warning))
            rx.state = 'confirmed'
        return True

    def action_cancel(self):
        self.write({'state': 'cancel'})
        return True

    def action_draft(self):
        self.write({'state': 'draft'})
        return True

    def action_print(self):
        return self.env.ref('clinic_management.action_report_clinic_prescription').report_action(self)


class ClinicPrescriptionLine(models.Model):
    _name = 'clinic.prescription.line'
    _description = 'Prescription Line'
    _order = 'sequence, id'

    sequence = fields.Integer(default=10)
    prescription_id = fields.Many2one('clinic.prescription', required=True, ondelete='cascade', index=True)
    product_id = fields.Many2one('product.product', string='Medicine',
                                 domain=[('clinic_service_type', '=', 'medicine')])
    name = fields.Char(string='Medicine Name', compute='_compute_name', store=True, readonly=False, required=True)
    dose = fields.Char(default='1', help='e.g. 1 tablet, 5 ml')
    route = fields.Selection([
        ('oral', 'Oral'), ('topical', 'Topical'), ('inhaled', 'Inhaled'), ('iv', 'IV'), ('im', 'IM'),
        ('sc', 'Subcutaneous'), ('eye', 'Eye drops'), ('ear', 'Ear drops'), ('nasal', 'Nasal'),
        ('rectal', 'Rectal'), ('other', 'Other'),
    ], default='oral')
    frequency = fields.Selection(FREQUENCIES, default='twice', required=True)
    duration_days = fields.Integer(string='Days', default=5)
    quantity = fields.Float(compute='_compute_quantity', store=True, readonly=False,
                            help='Suggested pack units: dose x times per day x days.')
    instructions = fields.Char(help='e.g. after meals')
    allergy_warning = fields.Char(compute='_compute_allergy_warning')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('name') and vals.get('product_id'):
                vals['name'] = self.env['product.product'].browse(vals['product_id']).display_name
        return super().create(vals_list)

    @api.depends('product_id')
    def _compute_name(self):
        for line in self:
            if line.product_id:
                line.name = line.product_id.display_name

    @api.depends('dose', 'frequency', 'duration_days')
    def _compute_quantity(self):
        for line in self:
            try:
                dose = float((line.dose or '1').split()[0].replace(',', '.'))
            except ValueError:
                dose = 1.0
            per_day = DOSES_PER_DAY.get(line.frequency)
            line.quantity = dose * per_day * (line.duration_days or 1) if per_day else 1.0

    @api.depends('name', 'product_id', 'prescription_id.patient_id.allergy_ids')
    def _compute_allergy_warning(self):
        _ = self.env._
        for line in self:
            allergies = line.prescription_id.patient_id.allergy_ids
            hits = allergies & line.product_id.product_tmpl_id.clinic_allergy_ids
            text = (line.name or '').lower()
            for allergy in allergies - hits:
                if any(word in text for word in allergy._keyword_list()):
                    hits |= allergy
            line.allergy_warning = _('%(med)s: patient is allergic to %(allergy)s', med=line.name,
                                     allergy=', '.join(hits.mapped('name'))) if hits else False
