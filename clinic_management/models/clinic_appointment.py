import uuid
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

APPOINTMENT_STATES = [
    ('draft', 'Requested'),
    ('confirmed', 'Confirmed'),
    ('arrived', 'Waiting'),
    ('in_consultation', 'In Consultation'),
    ('done', 'Done'),
    ('no_show', 'No Show'),
    ('cancel', 'Cancelled'),
]
ACTIVE_STATES = ('draft', 'confirmed', 'arrived', 'in_consultation', 'done')


class ClinicAppointment(models.Model):
    _name = 'clinic.appointment'
    _description = 'Appointment'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'portal.mixin']
    _order = 'start desc, id desc'

    name = fields.Char(string='Reference', default='/', copy=False, readonly=True, index='trigram')
    patient_id = fields.Many2one('clinic.patient', required=True, tracking=True, index=True)
    partner_id = fields.Many2one(related='patient_id.partner_id', store=True)
    patient_phone = fields.Char(related='patient_id.phone')
    medical_alert = fields.Char(related='patient_id.medical_alert')
    doctor_id = fields.Many2one('clinic.doctor', required=True, tracking=True, index=True)
    doctor_user_id = fields.Many2one(related='doctor_id.user_id', store=True)
    specialty_id = fields.Many2one(related='doctor_id.specialty_id', store=True)
    room_id = fields.Many2one('clinic.room', compute='_compute_room_id', store=True, readonly=False)
    start = fields.Datetime(required=True, tracking=True, index=True)
    duration = fields.Float(string='Duration (hours)', compute='_compute_duration', store=True, readonly=False)
    stop = fields.Datetime(compute='_compute_stop', store=True, index=True)
    appointment_type = fields.Selection([
        ('new', 'New Visit'),
        ('follow_up', 'Follow-up'),
        ('procedure', 'Procedure'),
        ('teleconsult', 'Tele-consultation'),
    ], string='Visit Type', compute='_compute_appointment_type', store=True, readonly=False, tracking=True)
    source = fields.Selection([
        ('reception', 'Reception'), ('phone', 'Phone'), ('website', 'Website'), ('portal', 'Patient Portal'),
        ('walk_in', 'Walk-in'),
    ], default='reception', required=True)
    reason = fields.Char(string='Reason for Visit')
    note = fields.Text(string='Internal Note')
    state = fields.Selection(APPOINTMENT_STATES, default='draft', required=True, tracking=True, copy=False,
                             group_expand=True)
    color = fields.Integer(related='doctor_id.color')

    # Reception queue
    queue_number = fields.Integer(copy=False, readonly=True)
    arrived_time = fields.Datetime(copy=False, readonly=True)
    called_time = fields.Datetime(copy=False, readonly=True)
    consult_start = fields.Datetime(copy=False, readonly=True)
    consult_end = fields.Datetime(copy=False, readonly=True)
    wait_minutes = fields.Integer(compute='_compute_wait', store=True, string='Waiting (min)')
    consult_minutes = fields.Integer(compute='_compute_wait', store=True, string='Consultation (min)')
    call_count = fields.Integer(copy=False, readonly=True)

    # Tele-consultation
    video_url = fields.Char(string='Video Link', copy=False, readonly=True)

    # Insurance
    insurance_policy_id = fields.Many2one(related='patient_id.insurance_policy_id')
    eligibility_state = fields.Selection(related='patient_id.eligibility_state')
    approval_no = fields.Char(string='Insurance Approval No.', tracking=True)

    encounter_id = fields.Many2one('clinic.encounter', copy=False, readonly=True)
    reminder_sent = fields.Boolean(copy=False)
    cancel_reason = fields.Char(copy=False, tracking=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                vals['name'] = self.env['ir.sequence'].next_by_code('clinic.appointment') or '/'
        records = super().create(vals_list)
        for appt in records.filtered(lambda a: a.appointment_type == 'teleconsult' and not a.video_url):
            appt._set_video_url()
        return records

    def write(self, vals):
        res = super().write(vals)
        if vals.get('appointment_type') == 'teleconsult':
            for appt in self.filtered(lambda a: not a.video_url):
                appt._set_video_url()
        return res

    def _compute_access_url(self):
        super()._compute_access_url()
        for appt in self:
            appt.access_url = f'/my/clinic/appointment/{appt.id}'

    def _set_video_url(self):
        base = (self.company_id.clinic_tele_base_url or 'https://meet.jit.si/').rstrip('/') + '/'
        self.video_url = f'{base}clinic-{uuid.uuid4().hex[:16]}'

    @api.depends('doctor_id')
    def _compute_room_id(self):
        for appt in self:
            if appt.doctor_id and not appt.room_id:
                appt.room_id = appt.doctor_id.room_id

    @api.depends('doctor_id')
    def _compute_duration(self):
        for appt in self:
            if not appt.duration:
                appt.duration = (appt.doctor_id.slot_duration or 20) / 60.0

    @api.depends('start', 'duration')
    def _compute_stop(self):
        for appt in self:
            appt.stop = appt.start + timedelta(hours=appt.duration or 0.25) if appt.start else False

    @api.depends('patient_id', 'doctor_id', 'start')
    def _compute_appointment_type(self):
        for appt in self:
            if appt.appointment_type in ('procedure', 'teleconsult'):
                continue
            appt.appointment_type = 'follow_up' if appt._is_follow_up() else 'new'

    def _is_follow_up(self):
        self.ensure_one()
        if not (self.patient_id and self.doctor_id and self.start):
            return False
        days = self.company_id.clinic_follow_up_days or self.env.company.clinic_follow_up_days
        if not days:
            return False
        return bool(self.sudo().search_count([
            ('id', '!=', self._origin.id or 0),
            ('patient_id', '=', self.patient_id.id),
            ('doctor_id', '=', self.doctor_id.id),
            ('state', '=', 'done'),
            ('appointment_type', 'in', ('new', 'teleconsult')),
            ('start', '<', self.start),
            ('start', '>=', self.start - timedelta(days=days)),
        ], limit=1))

    @api.depends('arrived_time', 'consult_start', 'consult_end')
    def _compute_wait(self):
        for appt in self:
            appt.wait_minutes = int((appt.consult_start - appt.arrived_time).total_seconds() // 60) \
                if appt.arrived_time and appt.consult_start else 0
            appt.consult_minutes = int((appt.consult_end - appt.consult_start).total_seconds() // 60) \
                if appt.consult_start and appt.consult_end else 0

    @api.constrains('start', 'stop', 'doctor_id', 'patient_id', 'state')
    def _check_overlap(self):
        _ = self.env._
        for appt in self:
            if appt.state not in ACTIVE_STATES or not appt.start:
                continue
            base = [('id', '!=', appt.id), ('state', 'in', ACTIVE_STATES),
                    ('start', '<', appt.stop), ('stop', '>', appt.start)]
            clash = self.sudo().search(base + [('doctor_id', '=', appt.doctor_id.id)], limit=1)
            if clash:
                raise ValidationError(_('%(doctor)s already has appointment %(ref)s at this time.',
                                        doctor=appt.doctor_id.name, ref=clash.name))
            clash = self.sudo().search(base + [('patient_id', '=', appt.patient_id.id)], limit=1)
            if clash:
                raise ValidationError(_('%(patient)s already has appointment %(ref)s at this time.',
                                        patient=appt.patient_id.name, ref=clash.name))

    @api.onchange('start', 'doctor_id')
    def _onchange_check_schedule(self):
        if self.start and self.stop and self.doctor_id and self.doctor_id.schedule_ids \
                and not self.doctor_id.is_slot_working(self.start, self.stop):
            return {'warning': {
                'title': self.env._('Outside working hours'),
                'message': self.env._('%s does not work at this time or is on leave.', self.doctor_id.name),
            }}

    # ------------------------------------------------------------------
    # Workflow
    # ------------------------------------------------------------------
    def action_confirm(self):
        template = self.env.ref('clinic_management.mail_template_appointment_confirmed', raise_if_not_found=False)
        for appt in self.filtered(lambda a: a.state == 'draft'):
            appt.state = 'confirmed'
            if template and appt.patient_id.email:
                appt.with_context(force_send=False).message_post_with_source(
                    template, subtype_xmlid='mail.mt_comment')
        return True

    def action_check_in(self):
        _ = self.env._
        for appt in self:
            if appt.state not in ('draft', 'confirmed'):
                raise UserError(_('Only booked appointments can be checked in.'))
            start, end = appt.doctor_id._utc_day_bounds(fields.Date.context_today(self))
            last = self.sudo().search([('doctor_id', '=', appt.doctor_id.id), ('arrived_time', '>=', start),
                                       ('arrived_time', '<', end)], order='queue_number desc', limit=1)
            appt.write({'state': 'arrived', 'arrived_time': fields.Datetime.now(),
                        'queue_number': (last.queue_number or 0) + 1})
        return True

    def action_call(self):
        for appt in self:
            if appt.state not in ('arrived', 'in_consultation'):
                raise UserError(self.env._('Only waiting patients can be called.'))
            appt.write({'called_time': fields.Datetime.now(), 'call_count': appt.call_count + 1})
        return True

    def action_start_consultation(self):
        self.ensure_one()
        _ = self.env._
        if self.state not in ('draft', 'confirmed', 'arrived', 'in_consultation'):
            raise UserError(_('This appointment cannot start a consultation.'))
        if self.state in ('draft', 'confirmed'):
            self.action_check_in()
        if not self.encounter_id:
            encounter = self.env['clinic.encounter'].create(self._prepare_encounter_vals())
            self.encounter_id = encounter
        vals = {'state': 'in_consultation'}
        if not self.consult_start:
            vals['consult_start'] = fields.Datetime.now()
        if not self.called_time:
            vals['called_time'] = fields.Datetime.now()
        self.write(vals)
        return self.action_open_encounter()

    def _prepare_encounter_vals(self):
        self.ensure_one()
        doctor = self.doctor_id
        product = doctor.follow_up_product_id if self.appointment_type == 'follow_up' \
            and doctor.follow_up_product_id else doctor.consultation_product_id
        services = []
        if product:
            services.append((0, 0, {'product_id': product.id, 'quantity': 1, 'price_unit': product.lst_price}))
        return {
            'patient_id': self.patient_id.id,
            'doctor_id': doctor.id,
            'appointment_id': self.id,
            'chief_complaint': self.reason,
            'service_line_ids': services,
            'company_id': self.company_id.id,
            'approval_no': self.approval_no,
        }

    def action_open_encounter(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'res_model': 'clinic.encounter', 'view_mode': 'form',
            'res_id': self.encounter_id.id, 'target': 'current',
        }

    def _mark_done(self):
        self.filtered(lambda a: a.state != 'done').write({'state': 'done', 'consult_end': fields.Datetime.now()})

    def action_no_show(self):
        self.filtered(lambda a: a.state in ('draft', 'confirmed')).write({'state': 'no_show'})
        return True

    def action_cancel(self):
        _ = self.env._
        for appt in self:
            if appt.state in ('in_consultation', 'done'):
                raise UserError(_('A started or finished appointment cannot be cancelled.'))
        self.write({'state': 'cancel'})
        template = self.env.ref('clinic_management.mail_template_appointment_cancelled', raise_if_not_found=False)
        if template:
            for appt in self.filtered(lambda a: a.patient_id.email):
                appt.message_post_with_source(template, subtype_xmlid='mail.mt_comment')
        return True

    def action_reset(self):
        self.filtered(lambda a: a.state in ('cancel', 'no_show')).write({'state': 'draft'})
        return True

    def action_check_eligibility(self):
        return self.patient_id.action_check_eligibility()

    def action_join_video(self):
        self.ensure_one()
        if not self.video_url:
            self._set_video_url()
        return {'type': 'ir.actions.act_url', 'url': self.video_url, 'target': 'new'}

    def action_send_reminder(self):
        template = self.env.ref('clinic_management.mail_template_appointment_reminder', raise_if_not_found=False)
        for appt in self:
            if template and appt.patient_id.email:
                appt.message_post_with_source(template, subtype_xmlid='mail.mt_comment')
            appt._log_sms(self.env._('Reminder: your appointment %(ref)s with %(doctor)s on %(when)s.',
                                     ref=appt.name, doctor=appt.doctor_id.name, when=appt._local_start_str()))
            appt.reminder_sent = True
        return True

    def _log_sms(self, body):
        """SMS gateway placeholder: logs the message on the chatter."""
        self.ensure_one()
        if self.patient_id.phone:
            self.message_post(body=self.env._('SMS (simulation) to %(phone)s: %(body)s',
                                              phone=self.patient_id.phone, body=body),
                              message_type='comment', subtype_xmlid='mail.mt_note')

    def _local_start_str(self):
        self.ensure_one()
        if not self.start:
            return ''
        return self.doctor_id._to_local(self.start).strftime('%Y-%m-%d %H:%M')

    # ------------------------------------------------------------------
    # Crons
    # ------------------------------------------------------------------
    @api.model
    def _cron_reminders(self):
        now = fields.Datetime.now()
        for company in self.env['res.company'].search([]):
            hours = company.clinic_reminder_hours or 24
            appts = self.search([('company_id', '=', company.id), ('state', 'in', ('draft', 'confirmed')),
                                 ('reminder_sent', '=', False), ('start', '>', now),
                                 ('start', '<=', now + timedelta(hours=hours))])
            appts.action_send_reminder()

    @api.model
    def _cron_no_show(self):
        now = fields.Datetime.now()
        for company in self.env['res.company'].search([('clinic_auto_no_show', '=', True)]):
            self.search([('company_id', '=', company.id), ('state', 'in', ('draft', 'confirmed')),
                         ('stop', '<', now - timedelta(hours=2))]).action_no_show()

    # ------------------------------------------------------------------
    # Queue screen
    # ------------------------------------------------------------------
    @api.model
    def get_queue_data(self, company_id=None):
        company = self.env['res.company'].browse(company_id) if company_id else self.env.company
        doctors = self.env['clinic.doctor'].search([('company_id', 'in', (company.id, False))])
        if not doctors:
            return {'doctors': [], 'last_call': False}
        start, end = doctors[:1]._utc_day_bounds(fields.Date.context_today(self))
        appts = self.search([('company_id', '=', company.id), ('arrived_time', '>=', start),
                             ('arrived_time', '<', end), ('state', 'in', ('arrived', 'in_consultation'))],
                            order='queue_number')
        result = []
        for doctor in appts.doctor_id:
            mine = appts.filtered(lambda a: a.doctor_id == doctor)
            current = mine.filtered(lambda a: a.state == 'in_consultation' or a.called_time)
            current = current.sorted(lambda a: a.called_time or a.consult_start or a.arrived_time)[-1:] \
                if current else current
            result.append({
                'doctor': doctor.name,
                'specialty': doctor.specialty_id.name,
                'room': (current.room_id or doctor.room_id).name or '',
                'current': current.queue_number if current else False,
                'waiting': [a.queue_number for a in mine.filtered(lambda a: a.state == 'arrived' and a != current)],
            })
        last = appts.filtered('called_time').sorted('called_time')[-1:]
        return {
            'doctors': result,
            'last_call': last and {
                'key': f'{last.id}-{last.call_count}',
                'number': last.queue_number,
                'doctor': last.doctor_id.name,
                'room': (last.room_id or last.doctor_id.room_id).name or '',
            } or False,
        }
