from datetime import datetime, time, timedelta

import pytz

from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools.date_utils import float_to_time

WEEKDAYS = [
    ('0', 'Monday'), ('1', 'Tuesday'), ('2', 'Wednesday'), ('3', 'Thursday'),
    ('4', 'Friday'), ('5', 'Saturday'), ('6', 'Sunday'),
]


class ClinicDoctor(models.Model):
    _name = 'clinic.doctor'
    _description = 'Doctor'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'image.mixin']
    _order = 'sequence, name'

    name = fields.Char(required=True, tracking=True)
    sequence = fields.Integer(default=10)
    title = fields.Char(string='Title', translate=True, help='e.g. Consultant, Specialist, Resident')
    user_id = fields.Many2one('res.users', string='Related User', tracking=True,
                              help='The user who logs in as this doctor. Used for access rules.')
    partner_id = fields.Many2one('res.partner', string='Contact', copy=False)
    specialty_id = fields.Many2one('clinic.specialty', required=True, tracking=True)
    license_no = fields.Char(string='SCFHS License No.')
    phone = fields.Char()
    email = fields.Char()
    color = fields.Integer()
    room_id = fields.Many2one('clinic.room', string='Default Room')
    slot_duration = fields.Integer(string='Slot (minutes)', default=20, required=True)
    consultation_product_id = fields.Many2one(
        'product.product', string='Consultation Service',
        domain=[('clinic_service_type', '=', 'consultation')])
    follow_up_product_id = fields.Many2one(
        'product.product', string='Follow-up Service',
        domain=[('clinic_service_type', '=', 'follow_up')])
    consultation_fee = fields.Float(related='consultation_product_id.lst_price', string='Consultation Fee')
    follow_up_fee = fields.Float(related='follow_up_product_id.lst_price', string='Follow-up Fee')
    offers_teleconsult = fields.Boolean(string='Tele-consultation')
    tz = fields.Selection('_tz_get', string='Timezone', required=True,
                          default=lambda self: self.env.user.tz or 'Asia/Riyadh')
    schedule_ids = fields.One2many('clinic.doctor.schedule', 'doctor_id', string='Weekly Schedule', copy=True)
    leave_ids = fields.One2many('clinic.doctor.leave', 'doctor_id', string='Leaves')
    bio = fields.Html(string='Biography', translate=True)
    languages = fields.Char(default='العربية, English')
    signature = fields.Binary(attachment=True)
    website_published = fields.Boolean(string='Bookable Online', default=True)
    appointment_ids = fields.One2many('clinic.appointment', 'doctor_id')
    today_count = fields.Integer(compute='_compute_today_count', string='Today')
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company)
    active = fields.Boolean(default=True)

    @api.model
    def _tz_get(self):
        return [(tz, tz) for tz in pytz.common_timezones]

    @api.constrains('slot_duration')
    def _check_slot(self):
        for doctor in self:
            if doctor.slot_duration < 5 or doctor.slot_duration > 240:
                raise ValidationError(self.env._('The slot length must be between 5 and 240 minutes.'))

    def _compute_today_count(self):
        start, end = self._utc_day_bounds(fields.Date.context_today(self))
        counts = dict(self.env['clinic.appointment']._read_group(
            [('doctor_id', 'in', self.ids), ('start', '>=', start), ('start', '<', end),
             ('state', 'not in', ('cancel', 'no_show'))], ['doctor_id'], ['__count']))
        for doctor in self:
            doctor.today_count = counts.get(doctor, 0)

    def _get_tz(self):
        return pytz.timezone(self[:1].tz or self.env.user.tz or 'Asia/Riyadh')

    def _utc_day_bounds(self, day):
        tz = self._get_tz()
        start = tz.localize(datetime.combine(day, time.min)).astimezone(pytz.utc).replace(tzinfo=None)
        return start, start + timedelta(days=1)

    def _to_local(self, dt):
        return pytz.utc.localize(dt).astimezone(self._get_tz())

    def _working_intervals(self, day):
        """UTC naive (start, stop, room) intervals for a date."""
        self.ensure_one()
        tz = self._get_tz()
        intervals = []
        for line in self.schedule_ids.filtered(lambda s: s.weekday == str(day.weekday())):
            start = tz.localize(datetime.combine(day, float_to_time(line.hour_from)))
            if line.hour_to >= 24:
                stop = tz.localize(datetime.combine(day + timedelta(days=1), time.min))
            else:
                stop = tz.localize(datetime.combine(day, float_to_time(line.hour_to)))
            intervals.append((start.astimezone(pytz.utc).replace(tzinfo=None),
                              stop.astimezone(pytz.utc).replace(tzinfo=None),
                              line.room_id or self.room_id))
        return intervals

    def get_available_slots(self, day, exclude_appointment=None):
        """Free slots of one day: list of dicts with UTC start/stop and the local label."""
        self.ensure_one()
        now = fields.Datetime.now()
        day_start, day_end = self._utc_day_bounds(day)
        leaves = self.leave_ids.filtered(lambda l: l.date_from <= day <= l.date_to)
        if leaves:
            return []
        busy_domain = [
            ('doctor_id', '=', self.id), ('state', 'not in', ('cancel', 'no_show')),
            ('start', '<', day_end + timedelta(days=1)), ('stop', '>', day_start - timedelta(days=1)),
        ]
        if exclude_appointment:
            busy_domain.append(('id', '!=', exclude_appointment.id))
        busy = [(a.start, a.stop) for a in self.env['clinic.appointment'].sudo().search(busy_domain)]
        step = timedelta(minutes=self.slot_duration)
        slots = []
        for start, stop, room in self._working_intervals(day):
            cursor = start
            while cursor + step <= stop:
                slot_end = cursor + step
                if cursor > now and not any(b_start < slot_end and b_stop > cursor for b_start, b_stop in busy):
                    local = self._to_local(cursor)
                    slots.append({
                        'start': cursor, 'stop': slot_end, 'room_id': room.id,
                        'label': local.strftime('%H:%M'),
                        'value': fields.Datetime.to_string(cursor),
                        'period': 'am' if local.hour < 12 else 'pm',
                    })
                cursor = slot_end
        return slots

    def is_slot_working(self, start, stop):
        self.ensure_one()
        day = self._to_local(start).date()
        if self.leave_ids.filtered(lambda l: l.date_from <= day <= l.date_to):
            return False
        return any(w_start <= start and stop <= w_stop for w_start, w_stop, __ in self._working_intervals(day))

    def action_view_appointments(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('clinic_management.action_clinic_appointment')
        action['domain'] = [('doctor_id', '=', self.id)]
        action['context'] = {'default_doctor_id': self.id}
        return action


class ClinicDoctorSchedule(models.Model):
    _name = 'clinic.doctor.schedule'
    _description = 'Doctor Working Hours'
    _order = 'weekday, hour_from'

    doctor_id = fields.Many2one('clinic.doctor', required=True, ondelete='cascade', index=True)
    weekday = fields.Selection(WEEKDAYS, required=True, default='6')
    hour_from = fields.Float(string='From', required=True, default=16.0)
    hour_to = fields.Float(string='To', required=True, default=22.0)
    room_id = fields.Many2one('clinic.room')

    @api.constrains('hour_from', 'hour_to')
    def _check_hours(self):
        for line in self:
            if not (0 <= line.hour_from < line.hour_to <= 24):
                raise ValidationError(self.env._('Working hours must be within the day and "From" before "To".'))
            overlap = line.doctor_id.schedule_ids.filtered(
                lambda o: o != line and o.weekday == line.weekday
                and o.hour_from < line.hour_to and o.hour_to > line.hour_from)
            if overlap:
                raise ValidationError(self.env._('Working hours of the same day overlap for %s.',
                                                 line.doctor_id.name))


class ClinicDoctorLeave(models.Model):
    _name = 'clinic.doctor.leave'
    _description = 'Doctor Leave'
    _order = 'date_from desc'

    doctor_id = fields.Many2one('clinic.doctor', required=True, ondelete='cascade', index=True)
    date_from = fields.Date(required=True, default=fields.Date.context_today)
    date_to = fields.Date(required=True, default=fields.Date.context_today)
    reason = fields.Char()

    @api.constrains('date_from', 'date_to')
    def _check_dates(self):
        for leave in self:
            if leave.date_to < leave.date_from:
                raise ValidationError(self.env._('The leave end date is before its start date.'))
