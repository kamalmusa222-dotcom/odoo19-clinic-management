import re
from datetime import timedelta

from odoo import fields, http
from odoo.exceptions import ValidationError
from odoo.http import request

PHONE_RE = re.compile(r'^\+?[0-9 ]{8,15}$')
EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')


class ClinicWebsite(http.Controller):

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _company(self):
        return request.website.company_id if getattr(request, 'website', None) else request.env.company

    def _doctors(self, specialty=None):
        domain = [('website_published', '=', True), ('schedule_ids', '!=', False),
                  ('company_id', 'in', (self._company().id, False))]
        if specialty:
            domain.append(('specialty_id', '=', specialty.id))
        return request.env['clinic.doctor'].sudo().search(domain)

    def _int(self, value):
        try:
            return int(value)
        except (TypeError, ValueError):
            return 0

    def _my_patients(self):
        user = request.env.user
        if user._is_public():
            return request.env['clinic.patient']
        partner = user.partner_id
        return request.env['clinic.patient'].sudo().search(
            ['|', ('partner_id', '=', partner.id), ('partner_id.parent_id', '=', partner.id)])

    def _booking_days(self, doctor):
        company = self._company()
        today = fields.Date.context_today(doctor)
        horizon = company.clinic_booking_days_ahead or 30
        weekdays = set(doctor.schedule_ids.mapped('weekday'))
        days = []
        for i in range(horizon + 1):
            day = today + timedelta(days=i)
            if str(day.weekday()) in weekdays and not doctor.leave_ids.filtered(
                    lambda l, d=day: l.date_from <= d <= l.date_to):
                days.append(day)
        return days

    # ------------------------------------------------------------------
    # Online booking
    # ------------------------------------------------------------------
    @http.route('/clinic', type='http', auth='public', website=True, sitemap=True)
    def clinic_home(self, **kwargs):
        return request.redirect('/clinic/book')

    @http.route('/clinic/book', type='http', auth='public', website=True, sitemap=True)
    def clinic_book(self, specialty_id=None, doctor_id=None, date=None, **kwargs):
        Specialty = request.env['clinic.specialty'].sudo()
        doctors_all = self._doctors()
        specialties = Specialty.search([('website_published', '=', True), ('id', 'in', doctors_all.specialty_id.ids)])
        specialty = Specialty.browse(self._int(specialty_id)).exists() & specialties
        doctor = request.env['clinic.doctor'].sudo().browse(self._int(doctor_id)).exists() & doctors_all
        if doctor and not specialty:
            specialty = doctor.specialty_id
        values = {
            'specialties': specialties,
            'specialty': specialty,
            'doctors': self._doctors(specialty) if specialty else doctors_all.browse(),
            'doctor': doctor,
            'days': [], 'day': False, 'slots': [],
            'error': kwargs.get('error'),
        }
        if doctor:
            days = self._booking_days(doctor)
            day = fields.Date.to_date(date) if date else False
            if day not in days:
                day = False
                for candidate in days:
                    if doctor.get_available_slots(candidate):
                        day = candidate
                        break
            values.update({'days': days, 'day': day, 'slots': doctor.get_available_slots(day) if day else []})
        return request.render('clinic_management.booking_page', values)

    @http.route('/clinic/book/confirm', type='http', auth='public', website=True, sitemap=False)
    def clinic_book_confirm(self, doctor_id=None, start=None, **kwargs):
        doctor = request.env['clinic.doctor'].sudo().browse(self._int(doctor_id)).exists() & self._doctors()
        if not doctor or not start:
            return request.redirect('/clinic/book')
        start_dt = fields.Datetime.to_datetime(start)
        local = doctor._to_local(start_dt)
        if start not in [s['value'] for s in doctor.get_available_slots(local.date())]:
            return request.redirect(f'/clinic/book?doctor_id={doctor.id}&error=taken')
        patients = self._my_patients()
        user = request.env.user
        values = {
            'doctor': doctor, 'start': start, 'local_start': local,
            'patients': patients,
            'partner': user.partner_id if not user._is_public() else False,
            'error': kwargs.get('error'), 'form': kwargs,
        }
        return request.render('clinic_management.booking_confirm', values)

    @http.route('/clinic/book/submit', type='http', auth='public', website=True, methods=['POST'], sitemap=False)
    def clinic_book_submit(self, **post):
        env = request.env
        _ = env._
        if post.get('website_hp'):
            return request.redirect('/clinic/book')
        doctor = env['clinic.doctor'].sudo().browse(self._int(post.get('doctor_id'))).exists() & self._doctors()
        start = post.get('start')
        if not doctor or not start:
            return request.redirect('/clinic/book')
        start_dt = fields.Datetime.to_datetime(start)
        slots = doctor.get_available_slots(doctor._to_local(start_dt).date())
        slot = next((s for s in slots if s['value'] == start), None)
        if not slot:
            return request.redirect(f'/clinic/book?doctor_id={doctor.id}&error=taken')

        def back(error):
            params = {k: v for k, v in post.items() if k in ('name', 'phone', 'email', 'national_id', 'birthdate',
                                                              'gender', 'reason', 'patient_id', 'tele')}
            values = {'doctor': doctor, 'start': start, 'local_start': doctor._to_local(start_dt),
                      'patients': self._my_patients(), 'error': error, 'form': params,
                      'partner': env.user.partner_id if not env.user._is_public() else False}
            return request.render('clinic_management.booking_confirm', values)

        patient = self._my_patients().browse(self._int(post.get('patient_id'))) & self._my_patients()
        if not patient:
            name = (post.get('name') or '').strip()
            phone = (post.get('phone') or '').strip()
            email = (post.get('email') or '').strip()
            nid = (post.get('national_id') or '').strip()
            if len(name) < 3:
                return back(_('Please enter the full name.'))
            if not PHONE_RE.match(phone):
                return back(_('Please enter a valid mobile number.'))
            if email and not EMAIL_RE.match(email):
                return back(_('Please enter a valid email address.'))
            if not (nid.isdigit() and len(nid) == 10 and nid[0] in '12'):
                return back(_('The national ID or Iqama number must have 10 digits and start with 1 or 2.'))
            Patient = env['clinic.patient'].sudo()
            patient = Patient.search([('national_id', '=', nid)], limit=1)
            if not patient:
                vals = {
                    'name': name, 'phone': phone, 'email': email or False, 'national_id': nid,
                    'id_type': 'national' if nid[0] == '1' else 'iqama',
                    'gender': post.get('gender') if post.get('gender') in ('male', 'female') else False,
                    'birthdate': post.get('birthdate') or False,
                    'lang': request.lang.code if request.lang else False,
                    'clinic_company_id': doctor.company_id.id or self._company().id,
                }
                if not env.user._is_public() and not self._my_patients():
                    vals['partner_id'] = env.user.partner_id.id
                    for key in ('name', 'lang'):
                        vals.pop(key)
                    if env.user.partner_id.email:
                        vals.pop('email')
                elif not env.user._is_public():
                    vals['parent_id'] = env.user.partner_id.id
                try:
                    patient = Patient.create(vals)
                except ValidationError as e:
                    return back(str(e))
        appt_vals = {
            'patient_id': patient.id, 'doctor_id': doctor.id, 'start': slot['start'],
            'duration': doctor.slot_duration / 60.0, 'room_id': slot['room_id'] or False,
            'reason': (post.get('reason') or '')[:200] or False,
            'source': 'website' if env.user._is_public() else 'portal',
            'company_id': doctor.company_id.id or self._company().id,
        }
        if post.get('tele') and doctor.offers_teleconsult:
            appt_vals['appointment_type'] = 'teleconsult'
        try:
            appt = env['clinic.appointment'].sudo().create(appt_vals)
        except ValidationError:
            return request.redirect(f'/clinic/book?doctor_id={doctor.id}&error=taken')
        if appt.company_id.clinic_booking_auto_confirm:
            appt.action_confirm()
        appt._log_sms(_('Your appointment %(ref)s with %(doctor)s on %(when)s is booked.',
                        ref=appt.name, doctor=doctor.name, when=appt._local_start_str()))
        return request.redirect(f'/clinic/book/done/{appt.id}?access_token={appt._portal_ensure_token()}')

    @http.route('/clinic/book/done/<int:appt_id>', type='http', auth='public', website=True, sitemap=False)
    def clinic_book_done(self, appt_id, access_token=None, **kwargs):
        appt = request.env['clinic.appointment'].sudo().browse(appt_id).exists()
        if not appt or not access_token or not appt.access_token or access_token != appt.access_token:
            return request.not_found()
        return request.render('clinic_management.booking_done', {'appt': appt, 'access_token': access_token})

    @http.route('/clinic/appointment/<int:appt_id>/cancel', type='http', auth='public', website=True,
                methods=['POST'], sitemap=False)
    def clinic_appointment_cancel(self, appt_id, access_token=None, **kwargs):
        appt = request.env['clinic.appointment'].sudo().browse(appt_id).exists()
        if not appt or not access_token or access_token != appt.access_token:
            return request.not_found()
        limit = appt.company_id.clinic_cancel_hours or 0
        if appt.state in ('draft', 'confirmed') and appt.start - timedelta(hours=limit) > fields.Datetime.now():
            appt.write({'cancel_reason': request.env._('Cancelled by the patient online')})
            appt.action_cancel()
        return request.redirect(f'/clinic/book/done/{appt.id}?access_token={access_token}')

    # ------------------------------------------------------------------
    # Document verification (QR)
    # ------------------------------------------------------------------
    @http.route('/clinic/verify/<string:kind>/<string:token>', type='http', auth='public', website=True,
                sitemap=False)
    def clinic_verify(self, kind, token, **kwargs):
        models = {'prescription': 'clinic.prescription', 'certificate': 'clinic.certificate'}
        record = False
        if kind in models and re.fullmatch(r'[0-9a-f]{32}', token or ''):
            record = request.env[models[kind]].sudo().search([('verify_token', '=', token)], limit=1)
        valid = bool(record) and record.state in ('confirmed', 'issued')
        return request.render('clinic_management.verify_page', {'record': record, 'kind': kind, 'valid': valid})

    # ------------------------------------------------------------------
    # Calling screen
    # ------------------------------------------------------------------
    @http.route('/clinic/queue', type='http', auth='user', website=False, sitemap=False)
    def clinic_queue(self, **kwargs):
        return request.render('clinic_management.queue_screen', {'company': request.env.company})

    @http.route('/clinic/queue/data', type='http', auth='user', website=False, sitemap=False)
    def clinic_queue_data(self, **kwargs):
        data = request.env['clinic.appointment'].get_queue_data(request.env.company.id)
        return request.make_json_response(data)
