from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

CLINICAL = 'clinic_management.group_clinic_nurse,clinic_management.group_clinic_doctor'


class ClinicEncounter(models.Model):
    _name = 'clinic.encounter'
    _description = 'Medical Visit'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'

    name = fields.Char(string='Reference', default='/', copy=False, readonly=True, index='trigram')
    patient_id = fields.Many2one('clinic.patient', required=True, index=True, tracking=True)
    partner_id = fields.Many2one(related='patient_id.partner_id', store=True)
    patient_age = fields.Char(related='patient_id.age_text', string='Age')
    patient_gender = fields.Selection(related='patient_id.gender')
    medical_alert = fields.Char(related='patient_id.medical_alert')
    doctor_id = fields.Many2one('clinic.doctor', required=True, index=True, tracking=True)
    doctor_user_id = fields.Many2one(related='doctor_id.user_id', store=True)
    specialty_id = fields.Many2one(related='doctor_id.specialty_id', store=True)
    appointment_id = fields.Many2one('clinic.appointment', readonly=True, copy=False)
    date = fields.Datetime(default=fields.Datetime.now, required=True)
    state = fields.Selection([
        ('in_progress', 'In Progress'),
        ('done', 'Completed'),
        ('cancel', 'Cancelled'),
    ], default='in_progress', required=True, tracking=True, copy=False)

    # Vital signs
    height = fields.Float(string='Height (cm)', groups=CLINICAL)
    weight = fields.Float(string='Weight (kg)', groups=CLINICAL)
    bmi = fields.Float(string='BMI', compute='_compute_bmi', store=True, digits=(4, 1), groups=CLINICAL)
    bmi_category = fields.Selection([
        ('under', 'Underweight'), ('normal', 'Normal'), ('over', 'Overweight'), ('obese', 'Obese'),
    ], compute='_compute_bmi', store=True, groups=CLINICAL)
    temperature = fields.Float(string='Temperature (°C)', digits=(3, 1), groups=CLINICAL)
    pulse = fields.Integer(string='Pulse (bpm)', groups=CLINICAL)
    bp_systolic = fields.Integer(string='BP Systolic', groups=CLINICAL)
    bp_diastolic = fields.Integer(string='BP Diastolic', groups=CLINICAL)
    respiratory_rate = fields.Integer(string='Resp. Rate (/min)', groups=CLINICAL)
    spo2 = fields.Integer(string='SpO2 (%)', groups=CLINICAL)
    glucose = fields.Integer(string='Blood Glucose (mg/dL)', groups=CLINICAL)
    pain_score = fields.Selection([(str(i), str(i)) for i in range(11)], string='Pain (0-10)', groups=CLINICAL)
    vitals_alert = fields.Text(compute='_compute_vitals_alert', store=True, groups=CLINICAL)
    vitals_by = fields.Many2one('res.users', string='Vitals Taken By', readonly=True, groups=CLINICAL)

    # SOAP
    chief_complaint = fields.Char(groups=CLINICAL)
    subjective = fields.Html(string='History (S)', groups=CLINICAL,
                             help='History of present illness, symptoms reported by the patient.')
    objective = fields.Html(string='Examination (O)', groups=CLINICAL)
    assessment = fields.Html(string='Assessment (A)', groups=CLINICAL)
    plan = fields.Html(string='Plan (P)', groups=CLINICAL)
    addendum = fields.Html(groups=CLINICAL, help='Notes added after the visit was completed.')
    diagnosis_ids = fields.One2many('clinic.encounter.diagnosis', 'encounter_id', string='Diagnoses',
                                    groups=CLINICAL)
    primary_icd_id = fields.Many2one('clinic.icd', compute='_compute_primary_icd', store=True,
                                     string='Primary Diagnosis', groups=CLINICAL)

    prescription_ids = fields.One2many('clinic.prescription', 'encounter_id')
    lab_request_ids = fields.One2many('clinic.lab.request', 'encounter_id')
    certificate_ids = fields.One2many('clinic.certificate', 'encounter_id')
    prescription_count = fields.Integer(compute='_compute_counts')
    lab_count = fields.Integer(compute='_compute_counts')
    certificate_count = fields.Integer(compute='_compute_counts')

    follow_up_date = fields.Date(string='Follow-up On')
    follow_up_appointment_id = fields.Many2one('clinic.appointment', readonly=True, copy=False)

    # Billing
    service_line_ids = fields.One2many('clinic.encounter.service', 'encounter_id', string='Services', copy=True)
    insurance_policy_id = fields.Many2one('clinic.insurance.policy', compute='_compute_policy', store=True,
                                          readonly=False, tracking=True)
    approval_no = fields.Char(string='Insurance Approval No.')
    amount_total = fields.Monetary(compute='_compute_amounts', store=True)
    amount_insurer = fields.Monetary(compute='_compute_amounts', store=True, string='Insurer Share')
    amount_patient = fields.Monetary(compute='_compute_amounts', store=True, string='Patient Share')
    invoice_ids = fields.One2many('account.move', 'clinic_encounter_id', string='Invoices')
    invoice_count = fields.Integer(compute='_compute_counts')
    billing_state = fields.Selection([
        ('none', 'Nothing to Bill'), ('to_invoice', 'To Invoice'), ('invoiced', 'Invoiced'), ('paid', 'Paid'),
    ], compute='_compute_billing_state', store=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    currency_id = fields.Many2one(related='company_id.currency_id')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                vals['name'] = self.env['ir.sequence'].next_by_code('clinic.encounter') or '/'
        return super().create(vals_list)

    def write(self, vals):
        vital_fields = {'height', 'weight', 'temperature', 'pulse', 'bp_systolic', 'bp_diastolic',
                        'respiratory_rate', 'spo2', 'glucose'}
        if vital_fields & set(vals) and 'vitals_by' not in vals:
            vals['vitals_by'] = self.env.uid
        locked = {'patient_id', 'doctor_id', 'subjective', 'objective', 'assessment', 'plan', 'chief_complaint'}
        if locked & set(vals) and any(e.state == 'done' for e in self) \
                and not self.env.user.has_group('clinic_management.group_clinic_manager'):
            raise UserError(self.env._('A completed visit is locked. Use the addendum for later notes.'))
        return super().write(vals)

    # ------------------------------------------------------------------
    # Computes
    # ------------------------------------------------------------------
    @api.depends('height', 'weight')
    def _compute_bmi(self):
        for enc in self:
            if enc.height and enc.weight:
                bmi = enc.weight / ((enc.height / 100.0) ** 2)
                enc.bmi = bmi
                enc.bmi_category = 'under' if bmi < 18.5 else 'normal' if bmi < 25 else 'over' if bmi < 30 \
                    else 'obese'
            else:
                enc.bmi = 0.0
                enc.bmi_category = False

    @api.depends('temperature', 'pulse', 'bp_systolic', 'bp_diastolic', 'respiratory_rate', 'spo2', 'glucose')
    def _compute_vitals_alert(self):
        _ = self.env._
        for enc in self:
            alerts = []
            if enc.temperature:
                if enc.temperature >= 38.0:
                    alerts.append(_('Fever (%s °C)', enc.temperature))
                elif enc.temperature < 35.0:
                    alerts.append(_('Hypothermia (%s °C)', enc.temperature))
            if enc.pulse:
                if enc.pulse > 100:
                    alerts.append(_('Tachycardia (%s bpm)', enc.pulse))
                elif enc.pulse < 50:
                    alerts.append(_('Bradycardia (%s bpm)', enc.pulse))
            if enc.bp_systolic or enc.bp_diastolic:
                if enc.bp_systolic >= 180 or enc.bp_diastolic >= 120:
                    alerts.append(_('Hypertensive crisis (%(s)s/%(d)s)', s=enc.bp_systolic, d=enc.bp_diastolic))
                elif enc.bp_systolic >= 140 or enc.bp_diastolic >= 90:
                    alerts.append(_('High blood pressure (%(s)s/%(d)s)', s=enc.bp_systolic, d=enc.bp_diastolic))
                elif enc.bp_systolic and enc.bp_systolic < 90:
                    alerts.append(_('Low blood pressure (%(s)s/%(d)s)', s=enc.bp_systolic, d=enc.bp_diastolic))
            if enc.respiratory_rate and not 12 <= enc.respiratory_rate <= 20:
                alerts.append(_('Abnormal respiratory rate (%s/min)', enc.respiratory_rate))
            if enc.spo2 and enc.spo2 < 94:
                alerts.append(_('Low oxygen saturation (%s%%)', enc.spo2))
            if enc.glucose:
                if enc.glucose >= 200:
                    alerts.append(_('High blood glucose (%s mg/dL)', enc.glucose))
                elif enc.glucose < 70:
                    alerts.append(_('Low blood glucose (%s mg/dL)', enc.glucose))
            enc.vitals_alert = '\n'.join(alerts) or False

    @api.depends('diagnosis_ids.diagnosis_type', 'diagnosis_ids.icd_id')
    def _compute_primary_icd(self):
        for enc in self:
            primary = enc.diagnosis_ids.filtered(lambda d: d.diagnosis_type == 'primary')[:1] or enc.diagnosis_ids[:1]
            enc.primary_icd_id = primary.icd_id

    def _compute_counts(self):
        for enc in self:
            enc.prescription_count = len(enc.prescription_ids)
            enc.lab_count = len(enc.lab_request_ids)
            enc.certificate_count = len(enc.certificate_ids)
            enc.invoice_count = len(enc.invoice_ids)

    @api.depends('patient_id')
    def _compute_policy(self):
        for enc in self:
            if enc.state == 'in_progress' or not enc.insurance_policy_id:
                enc.insurance_policy_id = enc.patient_id.insurance_policy_id if enc.patient_id.insurance_valid \
                    else False

    def _split_shares(self):
        """Insurer share per service line (keyed by line) and the insurer total."""
        self.ensure_one()
        lines = self.service_line_ids.filtered(lambda l: not l.subscription_id)
        if not self.insurance_policy_id:
            return {}, 0.0
        return self.insurance_policy_id.compute_split(
            [(line, line.service_type or 'other', line.price_subtotal) for line in lines])

    @api.depends('service_line_ids.insurer_amount', 'service_line_ids.price_subtotal',
                 'service_line_ids.subscription_id')
    def _compute_amounts(self):
        for enc in self:
            lines = enc.service_line_ids.filtered(lambda l: not l.subscription_id)
            enc.amount_total = sum(lines.mapped('price_subtotal'))
            enc.amount_insurer = sum(lines.mapped('insurer_amount'))
            enc.amount_patient = enc.amount_total - enc.amount_insurer

    @api.depends('invoice_ids.state', 'invoice_ids.payment_state', 'amount_total', 'state')
    def _compute_billing_state(self):
        for enc in self:
            invoices = enc.invoice_ids.filtered(lambda m: m.state == 'posted')
            patient_inv = invoices.filtered(lambda m: m.clinic_invoice_role == 'patient')
            if invoices:
                paid = all(m.payment_state in ('paid', 'in_payment', 'reversed') for m in patient_inv)
                enc.billing_state = 'paid' if paid else 'invoiced'
            elif enc.amount_total and enc.state != 'cancel':
                enc.billing_state = 'to_invoice'
            else:
                enc.billing_state = 'none'

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def action_done(self):
        _ = self.env._
        for enc in self:
            if enc.state != 'in_progress':
                continue
            if not enc.sudo().diagnosis_ids:
                raise UserError(_('Add at least one diagnosis before completing the visit.'))
            enc.state = 'done'
            enc.appointment_id._mark_done()
            enc.prescription_ids.filtered(lambda r: r.state == 'draft').action_confirm()
            enc.service_line_ids.subscription_id._check_completion()
            if enc.amount_total and not enc.invoice_ids:
                enc.sudo()._create_invoices()
        return True

    def action_cancel(self):
        for enc in self:
            if enc.invoice_ids.filtered(lambda m: m.state == 'posted'):
                raise UserError(self.env._('Cancel the invoices of %s first.', enc.name))
        self.write({'state': 'cancel'})
        self.appointment_id.filtered(lambda a: a.state == 'in_consultation').write({'state': 'arrived'})
        return True

    def action_reopen(self):
        self.filtered(lambda e: e.state == 'cancel').write({'state': 'in_progress'})
        return True

    def action_create_invoices(self):
        for enc in self:
            if enc.invoice_ids.filtered(lambda m: m.state != 'cancel'):
                raise UserError(self.env._('%s is already invoiced.', enc.name))
            enc._create_invoices()
        return self.action_view_invoices() if len(self) == 1 else True

    def _invoice_line_vals(self, line, amount):
        name = line.name or line.product_id.display_name
        return {'product_id': line.product_id.id, 'name': name, 'quantity': line.quantity,
                'price_unit': amount / line.quantity if line.quantity else amount,
                'tax_ids': [(6, 0, line.product_id.taxes_id.filtered(
                    lambda t: t.company_id == self.company_id).ids)]}

    def _create_invoices(self):
        """Patient invoice for the patient share, insurer invoice for the insurer share."""
        self.ensure_one()
        _ = self.env._
        policy = self.insurance_policy_id
        lines = self.service_line_ids.filtered(lambda l: not l.subscription_id)
        if policy and policy.requires_approval and not self.approval_no and any(
                l.service_type in ('procedure', 'radiology') and l.insurer_amount for l in lines):
            raise UserError(_('The insurer requires a pre-approval number for procedures and radiology.'))
        Move = self.env['account.move'].with_company(self.company_id)
        moves = Move
        patient_lines = [(0, 0, self._invoice_line_vals(l, l.patient_amount)) for l in lines if l.patient_amount]
        if patient_lines:
            moves |= Move.create({
                'move_type': 'out_invoice', 'partner_id': self.partner_id.id,
                'invoice_origin': self.name, 'clinic_encounter_id': self.id,
                'clinic_patient_id': self.patient_id.id, 'clinic_invoice_role': 'patient',
                'invoice_line_ids': patient_lines,
            })
        insurer_lines = [(0, 0, self._invoice_line_vals(l, l.insurer_amount)) for l in lines if l.insurer_amount]
        if insurer_lines:
            moves |= Move.create({
                'move_type': 'out_invoice', 'partner_id': policy.insurer_id.id,
                'invoice_origin': self.name, 'clinic_encounter_id': self.id,
                'clinic_patient_id': self.patient_id.id, 'clinic_invoice_role': 'insurer',
                'ref': _('%(patient)s - member %(member)s - approval %(approval)s',
                         patient=self.patient_id.name, member=self.patient_id.insurance_member_no or '-',
                         approval=self.approval_no or '-'),
                'invoice_line_ids': insurer_lines,
            })
        moves.action_post()
        return moves

    def action_view_invoices(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('account.action_move_out_invoice_type')
        action['domain'] = [('id', 'in', self.invoice_ids.ids)]
        action['context'] = {'create': False}
        if len(self.invoice_ids) == 1:
            action.update({'view_mode': 'form', 'res_id': self.invoice_ids.id,
                           'views': [(False, 'form')]})
        return action

    def _new_child_action(self, model, extra=None):
        self.ensure_one()
        ctx = {'default_encounter_id': self.id, 'default_patient_id': self.patient_id.id,
               'default_doctor_id': self.doctor_id.id}
        ctx.update(extra or {})
        return {'type': 'ir.actions.act_window', 'res_model': model, 'view_mode': 'form', 'target': 'current',
                'context': ctx}

    def action_new_prescription(self):
        return self._new_child_action('clinic.prescription')

    def action_new_lab(self):
        return self._new_child_action('clinic.lab.request', {'default_category': 'lab'})

    def action_new_radiology(self):
        return self._new_child_action('clinic.lab.request', {'default_category': 'radiology'})

    def action_new_sick_leave(self):
        return self._new_child_action('clinic.certificate', {'default_certificate_type': 'sick_leave'})

    def _related_action(self, model, records):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': model, 'view_mode': 'list,form',
                'domain': [('id', 'in', records.ids)], 'name': records._description,
                'context': {'default_encounter_id': self.id, 'default_patient_id': self.patient_id.id,
                            'default_doctor_id': self.doctor_id.id}}

    def action_view_prescriptions(self):
        return self._related_action('clinic.prescription', self.prescription_ids)

    def action_view_labs(self):
        return self._related_action('clinic.lab.request', self.lab_request_ids)

    def action_view_certificates(self):
        return self._related_action('clinic.certificate', self.certificate_ids)

    def action_book_follow_up(self):
        self.ensure_one()
        ctx = {'default_patient_id': self.patient_id.id, 'default_doctor_id': self.doctor_id.id,
               'default_appointment_type': 'follow_up', 'default_reason': self.env._('Follow-up of %s', self.name),
               'clinic_follow_up_of': self.id}
        return {'type': 'ir.actions.act_window', 'res_model': 'clinic.appointment', 'view_mode': 'form',
                'target': 'current', 'context': ctx}

    def action_open_patient(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': 'clinic.patient', 'view_mode': 'form',
                'res_id': self.patient_id.id}


class ClinicEncounterDiagnosis(models.Model):
    _name = 'clinic.encounter.diagnosis'
    _description = 'Visit Diagnosis'
    _order = 'sequence, id'

    sequence = fields.Integer(default=10)
    encounter_id = fields.Many2one('clinic.encounter', required=True, ondelete='cascade', index=True)
    patient_id = fields.Many2one(related='encounter_id.patient_id', store=True)
    icd_id = fields.Many2one('clinic.icd', string='ICD-10', required=True)
    diagnosis_type = fields.Selection([
        ('primary', 'Primary'), ('secondary', 'Secondary'), ('differential', 'Differential'),
    ], default='primary', required=True)
    certainty = fields.Selection([('confirmed', 'Confirmed'), ('provisional', 'Provisional')],
                                 default='confirmed')
    note = fields.Char()
    date = fields.Datetime(related='encounter_id.date', store=True)

    @api.constrains('diagnosis_type', 'encounter_id')
    def _check_single_primary(self):
        for diag in self.filtered(lambda d: d.diagnosis_type == 'primary'):
            if len(diag.encounter_id.diagnosis_ids.filtered(lambda d: d.diagnosis_type == 'primary')) > 1:
                raise ValidationError(self.env._('A visit has only one primary diagnosis.'))


class ClinicEncounterService(models.Model):
    _name = 'clinic.encounter.service'
    _description = 'Visit Service'
    _order = 'sequence, id'

    sequence = fields.Integer(default=10)
    encounter_id = fields.Many2one('clinic.encounter', required=True, ondelete='cascade', index=True)
    patient_id = fields.Many2one(related='encounter_id.patient_id', store=True)
    product_id = fields.Many2one('product.product', string='Service', required=True,
                                 domain=[('clinic_service_type', '!=', False), ('sale_ok', '=', True)])
    name = fields.Char(string='Description')
    service_type = fields.Selection(related='product_id.clinic_service_type', store=True)
    quantity = fields.Float(default=1.0, required=True)
    price_unit = fields.Float(string='Price', compute='_compute_price_unit', store=True, readonly=False)
    price_subtotal = fields.Monetary(compute='_compute_subtotal', store=True, string='Amount')
    subscription_id = fields.Many2one('clinic.package.subscription', string='From Package', readonly=True)
    insurer_amount = fields.Monetary(compute='_compute_shares', store=True)
    patient_amount = fields.Monetary(compute='_compute_shares', store=True)
    lab_request_id = fields.Many2one('clinic.lab.request', ondelete='set null')
    currency_id = fields.Many2one(related='encounter_id.currency_id')

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines._apply_packages()
        return lines

    def _apply_packages(self):
        Subscription = self.env['clinic.package.subscription']
        for line in self.filtered(lambda l: not l.subscription_id and l.encounter_id.state == 'in_progress'):
            sub = Subscription._find_for(line.patient_id, line.product_id)
            if sub:
                line.subscription_id = sub

    @api.depends('product_id')
    def _compute_price_unit(self):
        for line in self:
            line.price_unit = line.product_id.lst_price
            if line.product_id and not line.name:
                line.name = line.product_id.display_name

    @api.depends('encounter_id.service_line_ids.price_subtotal', 'encounter_id.service_line_ids.subscription_id',
                 'encounter_id.insurance_policy_id', 'subscription_id', 'price_subtotal')
    def _compute_shares(self):
        for encounter in self.encounter_id:
            shares, __ = encounter._split_shares()
            for line in self.filtered(lambda l: l.encounter_id == encounter):
                line.insurer_amount = shares.get(line, 0.0)
                line.patient_amount = 0.0 if line.subscription_id else line.price_subtotal - line.insurer_amount
        for line in self.filtered(lambda l: not l.encounter_id):
            line.insurer_amount = 0.0
            line.patient_amount = line.price_subtotal

    @api.depends('quantity', 'price_unit')
    def _compute_subtotal(self):
        for line in self:
            line.price_subtotal = line.quantity * line.price_unit
