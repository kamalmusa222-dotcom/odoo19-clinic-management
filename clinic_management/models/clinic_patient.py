from dateutil.relativedelta import relativedelta

from odoo import api, fields, models
from odoo.exceptions import ValidationError

BLOOD_TYPES = [
    ('a+', 'A+'), ('a-', 'A-'), ('b+', 'B+'), ('b-', 'B-'),
    ('ab+', 'AB+'), ('ab-', 'AB-'), ('o+', 'O+'), ('o-', 'O-'),
]


class ResPartner(models.Model):
    _inherit = 'res.partner'

    clinic_is_insurer = fields.Boolean(string='Medical Insurer')
    clinic_patient_ids = fields.One2many('clinic.patient', 'partner_id')


class ClinicPatient(models.Model):
    _name = 'clinic.patient'
    _description = 'Patient'
    _inherits = {'res.partner': 'partner_id'}
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'
    _rec_names_search = ['name', 'file_no', 'national_id', 'phone']

    partner_id = fields.Many2one('res.partner', required=True, ondelete='restrict', index=True)
    file_no = fields.Char(string='File No.', default='/', copy=False, readonly=True, index='trigram')
    national_id = fields.Char(string='ID Number', tracking=True, index=True)
    id_type = fields.Selection([
        ('national', 'National ID'), ('iqama', 'Iqama'), ('passport', 'Passport'), ('border', 'Border No.'),
    ], default='national', string='ID Type')
    birthdate = fields.Date(string='Birth Date', tracking=True)
    age = fields.Integer(compute='_compute_age', string='Age (years)')
    age_text = fields.Char(compute='_compute_age', string='Age Detail')
    gender = fields.Selection([('male', 'Male'), ('female', 'Female')], string='Sex', tracking=True)
    blood_type = fields.Selection(BLOOD_TYPES, string='Blood Group')
    marital_status = fields.Selection([
        ('single', 'Single'), ('married', 'Married'), ('divorced', 'Divorced'), ('widowed', 'Widowed'),
    ])
    occupation = fields.Char()
    nationality_id = fields.Many2one('res.country', string='Nationality')
    emergency_contact = fields.Char()
    emergency_phone = fields.Char()

    allergy_ids = fields.Many2many('clinic.allergy', string='Allergies', tracking=True)
    allergy_notes = fields.Text()
    chronic_icd_ids = fields.Many2many('clinic.icd', string='Chronic Diseases')
    surgical_history = fields.Text()
    family_history = fields.Text()
    current_medication = fields.Text(string='Current Medication')
    smoking = fields.Selection([('never', 'Never'), ('former', 'Former'), ('current', 'Current')])
    is_pregnant = fields.Boolean(string='Currently Pregnant')
    medical_alert = fields.Char(compute='_compute_medical_alert')

    insurance_policy_id = fields.Many2one('clinic.insurance.policy', string='Insurance Policy', tracking=True)
    insurance_member_no = fields.Char(string='Member No.')
    insurance_expiry = fields.Date()
    insurance_valid = fields.Boolean(compute='_compute_insurance_valid')
    eligibility_state = fields.Selection([
        ('unknown', 'Not Checked'), ('eligible', 'Eligible'), ('not_eligible', 'Not Eligible'),
    ], default='unknown', copy=False, tracking=True)
    eligibility_date = fields.Datetime(copy=False, readonly=True)

    primary_doctor_id = fields.Many2one('clinic.doctor', string='Primary Doctor')
    appointment_ids = fields.One2many('clinic.appointment', 'patient_id')
    encounter_ids = fields.One2many('clinic.encounter', 'patient_id')
    prescription_ids = fields.One2many('clinic.prescription', 'patient_id')
    lab_request_ids = fields.One2many('clinic.lab.request', 'patient_id')
    subscription_ids = fields.One2many('clinic.package.subscription', 'patient_id')
    appointment_count = fields.Integer(compute='_compute_counts')
    encounter_count = fields.Integer(compute='_compute_counts')
    prescription_count = fields.Integer(compute='_compute_counts')
    lab_count = fields.Integer(compute='_compute_counts')
    invoice_total_due = fields.Monetary(compute='_compute_due', string='Amount Due',
                                        currency_field='clinic_currency_id')
    clinic_currency_id = fields.Many2one('res.currency', compute='_compute_due')
    last_visit_date = fields.Datetime(compute='_compute_last_visit')
    clinic_company_id = fields.Many2one('res.company', string='Clinic Company', default=lambda s: s.env.company)
    clinic_active = fields.Boolean(string='Active Patient', default=True)

    _national_id_unique = models.Constraint(
        'UNIQUE(national_id, clinic_company_id)', 'A patient with this ID number already exists.')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('file_no', '/') == '/':
                vals['file_no'] = self.env['ir.sequence'].next_by_code('clinic.patient') or '/'
        return super().create(vals_list)

    @api.depends('name', 'file_no')
    def _compute_display_name(self):
        for patient in self:
            patient.display_name = f'[{patient.file_no}] {patient.name}' if patient.file_no and \
                patient.file_no != '/' else patient.name

    @api.constrains('national_id', 'id_type')
    def _check_national_id(self):
        for patient in self:
            nid = patient.national_id
            if nid and patient.id_type in ('national', 'iqama'):
                if not (nid.isdigit() and len(nid) == 10):
                    raise ValidationError(self.env._('A Saudi national ID or Iqama has 10 digits.'))
                if patient.id_type == 'national' and nid[0] != '1':
                    raise ValidationError(self.env._('A Saudi national ID starts with 1.'))
                if patient.id_type == 'iqama' and nid[0] != '2':
                    raise ValidationError(self.env._('An Iqama number starts with 2.'))

    @api.constrains('birthdate')
    def _check_birthdate(self):
        for patient in self:
            if patient.birthdate and patient.birthdate > fields.Date.context_today(self):
                raise ValidationError(self.env._('The date of birth cannot be in the future.'))

    @api.depends('birthdate')
    def _compute_age(self):
        _ = self.env._
        today = fields.Date.context_today(self)
        for patient in self:
            if not patient.birthdate:
                patient.age = 0
                patient.age_text = False
                continue
            delta = relativedelta(today, patient.birthdate)
            patient.age = delta.years
            if delta.years >= 2:
                patient.age_text = _('%s years', delta.years)
            elif delta.years or delta.months:
                patient.age_text = _('%s months', delta.years * 12 + delta.months)
            else:
                patient.age_text = _('%s days', (today - patient.birthdate).days)

    @api.depends('allergy_ids', 'chronic_icd_ids', 'is_pregnant')
    def _compute_medical_alert(self):
        _ = self.env._
        for patient in self:
            parts = []
            if patient.allergy_ids:
                parts.append(_('Allergic: %s', ', '.join(patient.allergy_ids.mapped('name'))))
            if patient.chronic_icd_ids:
                parts.append(_('Chronic: %s', ', '.join(patient.chronic_icd_ids.mapped('code'))))
            if patient.is_pregnant:
                parts.append(_('Pregnant'))
            patient.medical_alert = ' | '.join(parts) or False

    @api.depends('insurance_policy_id', 'insurance_expiry')
    def _compute_insurance_valid(self):
        today = fields.Date.context_today(self)
        for patient in self:
            policy = patient.insurance_policy_id
            patient.insurance_valid = bool(
                policy and policy.active
                and (not patient.insurance_expiry or patient.insurance_expiry >= today)
                and (not policy.date_end or policy.date_end >= today))

    def _compute_counts(self):
        def count(model):
            return dict(self.env[model]._read_group([('patient_id', 'in', self.ids)], ['patient_id'], ['__count']))
        appts = count('clinic.appointment')
        encs = count('clinic.encounter') if self.env['clinic.encounter'].has_access('read') else {}
        rxs = count('clinic.prescription') if self.env['clinic.prescription'].has_access('read') else {}
        labs = count('clinic.lab.request') if self.env['clinic.lab.request'].has_access('read') else {}
        for patient in self:
            patient.appointment_count = appts.get(patient, 0)
            patient.encounter_count = encs.get(patient, 0)
            patient.prescription_count = rxs.get(patient, 0)
            patient.lab_count = labs.get(patient, 0)

    def _compute_due(self):
        for patient in self:
            patient.clinic_currency_id = self.env.company.currency_id
            moves = self.env['account.move'].sudo().search([
                ('partner_id', '=', patient.partner_id.id), ('move_type', '=', 'out_invoice'),
                ('state', '=', 'posted'), ('payment_state', 'in', ('not_paid', 'partial'))])
            patient.invoice_total_due = sum(moves.mapped('amount_residual'))

    def _compute_last_visit(self):
        data = dict(self.env['clinic.appointment']._read_group(
            [('patient_id', 'in', self.ids), ('state', '=', 'done')], ['patient_id'], ['start:max']))
        for patient in self:
            patient.last_visit_date = data.get(patient)

    def action_check_eligibility(self):
        """NPHIES eligibility check (simulation: validity of the policy and the card)."""
        _ = self.env._
        for patient in self:
            ok = patient.insurance_valid and bool(patient.insurance_member_no)
            patient.write({'eligibility_state': 'eligible' if ok else 'not_eligible',
                           'eligibility_date': fields.Datetime.now()})
            mode = _('simulation') if self.env.company.clinic_simulation_mode else _('live')
            patient.message_post(body=_('NPHIES eligibility check (%(mode)s): %(result)s', mode=mode,
                                        result=_('eligible') if ok else _('not eligible')))
        if len(self) == 1:
            return {'type': 'ir.actions.client', 'tag': 'display_notification', 'params': {
                'type': 'success' if self.eligibility_state == 'eligible' else 'warning',
                'title': _('Insurance Eligibility'),
                'message': _('The patient is eligible.') if self.eligibility_state == 'eligible'
                else _('The patient is not eligible: check the policy, expiry date and member number.'),
                'sticky': False,
            }}
        return True

    def _action_related(self, xmlid, extra_ctx=None):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id(xmlid)
        action['domain'] = [('patient_id', '=', self.id)]
        action['context'] = dict({'default_patient_id': self.id}, **(extra_ctx or {}))
        return action

    def action_view_appointments(self):
        return self._action_related('clinic_management.action_clinic_appointment')

    def action_view_encounters(self):
        return self._action_related('clinic_management.action_clinic_encounter')

    def action_view_prescriptions(self):
        return self._action_related('clinic_management.action_clinic_prescription')

    def action_view_labs(self):
        return self._action_related('clinic_management.action_clinic_lab_request')

    def action_view_invoices(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('account.action_move_out_invoice_type')
        action['domain'] = [('partner_id', '=', self.partner_id.id), ('move_type', '=', 'out_invoice')]
        action['context'] = {'default_partner_id': self.partner_id.id, 'default_move_type': 'out_invoice'}
        return action

    def action_book_appointment(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'res_model': 'clinic.appointment', 'view_mode': 'form',
            'target': 'current', 'context': {'default_patient_id': self.id},
        }

    def get_timeline(self):
        """Medical history entries newest first, for the timeline tab and the portal."""
        self.ensure_one()
        _ = self.env._
        items = []
        for enc in self.encounter_ids.filtered(lambda e: e.state == 'done'):
            items.append({'date': enc.date, 'kind': 'encounter', 'icon': 'fa-stethoscope',
                          'title': _('Visit - %s', enc.doctor_id.name),
                          'detail': ', '.join(enc.diagnosis_ids.icd_id.mapped('display_name')) or enc.chief_complaint,
                          'record': enc})
        for rx in self.prescription_ids.filtered(lambda r: r.state == 'confirmed'):
            items.append({'date': rx.date, 'kind': 'prescription', 'icon': 'fa-medkit',
                          'title': _('Prescription %s', rx.name),
                          'detail': ', '.join(rx.line_ids.mapped('name')), 'record': rx})
        for lab in self.lab_request_ids.filtered(lambda r: r.state == 'done'):
            items.append({'date': lab.result_date or lab.date, 'kind': 'lab', 'icon': 'fa-flask',
                          'title': _('%(cat)s %(ref)s', cat=dict(lab._fields['category'].selection)[lab.category],
                                     ref=lab.name),
                          'detail': ', '.join(lab.line_ids.test_id.mapped('name')), 'record': lab})
        return sorted(items, key=lambda i: i['date'] or fields.Datetime.now(), reverse=True)

    timeline_html = fields.Html(compute='_compute_timeline_html', sanitize=False)

    def _compute_timeline_html(self):
        for patient in self:
            if not patient.id:
                patient.timeline_html = False
                continue
            try:
                items = patient.get_timeline()
            except Exception:  # noqa: BLE001 - access errors for users without clinical rights
                items = []
            patient.timeline_html = self.env['ir.qweb']._render(
                'clinic_management.patient_timeline', {'items': items})
