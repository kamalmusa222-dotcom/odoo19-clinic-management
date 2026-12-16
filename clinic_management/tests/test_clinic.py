from datetime import datetime, time, timedelta

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import HttpCase, TransactionCase, new_test_user, tagged


class ClinicCommon(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        cls.company = env.company
        if not env['account.journal'].search_count([('type', '=', 'sale'), ('company_id', '=', cls.company.id)]):
            env['account.chart.template'].try_loading('generic_coa', cls.company, install_demo=False)
        ref = env.ref
        cls.consult = ref('clinic_management.product_consultation_general')
        cls.follow = ref('clinic_management.product_follow_up')
        cls.cbc_test = ref('clinic_management.lab_test_cbc')
        cls.hgb_test = ref('clinic_management.lab_test_hgb')
        cls.xray = ref('clinic_management.product_rad_chest')
        cls.physio = ref('clinic_management.product_physio_session')
        cls.doctor_user = new_test_user(env, login='clinic_doc', groups='clinic_management.group_clinic_doctor',
                                        name='Doctor User')
        cls.doctor_user2 = new_test_user(env, login='clinic_doc2', groups='clinic_management.group_clinic_doctor',
                                         name='Doctor Two')
        cls.reception = new_test_user(env, login='clinic_rec', groups='clinic_management.group_clinic_receptionist',
                                      name='Reception User')
        schedule = [(0, 0, {'weekday': str(d), 'hour_from': 8.0, 'hour_to': 20.0}) for d in range(7)]
        cls.doctor = env['clinic.doctor'].create({
            'name': 'Dr. Test', 'specialty_id': ref('clinic_management.specialty_general').id,
            'user_id': cls.doctor_user.id, 'tz': 'UTC', 'slot_duration': 30,
            'consultation_product_id': cls.consult.id, 'follow_up_product_id': cls.follow.id,
            'schedule_ids': schedule,
        })
        cls.doctor2 = env['clinic.doctor'].create({
            'name': 'Dr. Two', 'specialty_id': ref('clinic_management.specialty_pediatrics').id,
            'user_id': cls.doctor_user2.id, 'tz': 'UTC', 'slot_duration': 20,
            'consultation_product_id': cls.consult.id, 'schedule_ids': schedule,
        })
        cls.insurer = env['res.partner'].create({'name': 'Test Insurance Co', 'is_company': True,
                                                 'clinic_is_insurer': True})
        cls.policy = env['clinic.insurance.policy'].create({
            'name': 'Class B', 'insurer_id': cls.insurer.id, 'coverage_percent': 80.0, 'copay_fixed': 20.0,
            'max_per_visit': 0.0,
        })
        cls.patient = env['clinic.patient'].create({
            'name': 'Ahmed Ali', 'national_id': '1012345678', 'gender': 'male',
            'birthdate': fields.Date.today() - timedelta(days=365 * 40), 'phone': '0500000001',
            'email': 'ahmed@example.com',
            'allergy_ids': [(6, 0, ref('clinic_management.allergy_penicillin').ids)],
        })
        cls.insured = env['clinic.patient'].create({
            'name': 'Sara Insured', 'national_id': '2012345678', 'id_type': 'iqama', 'gender': 'female',
            'insurance_policy_id': cls.policy.id, 'insurance_member_no': 'M-1',
            'insurance_expiry': fields.Date.today() + timedelta(days=100),
        })
        cls.tomorrow = fields.Date.today() + timedelta(days=1)

    def _at(self, hour, minute=0, day=None):
        return datetime.combine(day or self.tomorrow, time(hour, minute))

    def _appointment(self, patient, start, doctor=None, **kw):
        vals = {'patient_id': patient.id, 'doctor_id': (doctor or self.doctor).id, 'start': start}
        vals.update(kw)
        return self.env['clinic.appointment'].create(vals)


@tagged('post_install', '-at_install')
class TestClinic(ClinicCommon):

    def test_01_patient_file_and_id_validation(self):
        self.assertTrue(self.patient.file_no.startswith('MRN-'))
        self.assertIn(self.patient.age, (39, 40))
        self.assertIn('Penicillins', self.patient.medical_alert)
        with self.assertRaises(ValidationError):
            self.env['clinic.patient'].create({'name': 'Bad ID', 'national_id': '3123'})
        with self.assertRaises(ValidationError):
            self.env['clinic.patient'].create({'name': 'Bad Iqama', 'national_id': '1234567890', 'id_type': 'iqama'})
        self.assertTrue(self.insured.insurance_valid)
        self.insured.action_check_eligibility()
        self.assertEqual(self.insured.eligibility_state, 'eligible')

    def test_02_slots_and_overlap(self):
        slots = self.doctor.get_available_slots(self.tomorrow)
        self.assertEqual(len(slots), 24, '12 hours of 30-minute slots')
        appt = self._appointment(self.patient, self._at(9))
        self.assertAlmostEqual(appt.duration, 0.5)
        self.assertEqual(appt.stop, self._at(9, 30))
        slots = self.doctor.get_available_slots(self.tomorrow)
        self.assertEqual(len(slots), 23)
        self.assertNotIn(fields.Datetime.to_string(self._at(9)), [s['value'] for s in slots])
        with self.assertRaises(ValidationError):
            self._appointment(self.insured, self._at(9, 15))
        with self.assertRaises(ValidationError):
            self._appointment(self.patient, self._at(9), doctor=self.doctor2)
        # cancelled appointments free the slot
        appt.action_cancel()
        self._appointment(self.insured, self._at(9, 15))
        # leaves block the whole day
        self.doctor.leave_ids = [(0, 0, {'date_from': self.tomorrow, 'date_to': self.tomorrow})]
        self.assertFalse(self.doctor.get_available_slots(self.tomorrow))

    def test_03_full_visit_cash(self):
        appt = self._appointment(self.patient, self._at(10), reason='Sore throat')
        appt.action_confirm()
        self.assertEqual(appt.state, 'confirmed')
        appt.action_check_in()
        self.assertEqual((appt.state, appt.queue_number), ('arrived', 1))
        other = self._appointment(self.insured, self._at(10, 30))
        other.action_check_in()
        self.assertEqual(other.queue_number, 2)
        appt.action_call()
        queue = self.env['clinic.appointment'].get_queue_data()
        self.assertTrue(queue['last_call'])
        appt.action_start_consultation()
        enc = appt.encounter_id
        self.assertEqual(appt.state, 'in_consultation')
        self.assertEqual(enc.service_line_ids.product_id, self.consult)
        self.assertEqual(enc.chief_complaint, 'Sore throat')
        enc.write({'temperature': 38.6, 'pulse': 110, 'bp_systolic': 150, 'bp_diastolic': 95,
                   'height': 175, 'weight': 92})
        self.assertIn('Fever', enc.vitals_alert)
        self.assertIn('High blood pressure', enc.vitals_alert)
        self.assertEqual(enc.bmi_category, 'obese')
        with self.assertRaises(UserError):
            enc.action_done()
        enc.diagnosis_ids = [(0, 0, {'icd_id': self.env.ref('clinic_management.icd_j02_9').id})]
        enc.action_done()
        self.assertEqual(appt.state, 'done')
        self.assertEqual(enc.billing_state, 'invoiced')
        self.assertEqual(len(enc.invoice_ids), 1)
        invoice = enc.invoice_ids
        self.assertEqual(invoice.clinic_invoice_role, 'patient')
        self.assertAlmostEqual(invoice.amount_untaxed, 150.0)
        self.assertEqual(invoice.state, 'posted')
        with self.assertRaises(UserError):
            enc.with_user(self.doctor_user).write({'assessment': 'changed later'})
        enc.with_user(self.doctor_user).write({'addendum': '<p>Called the patient</p>'})

    def test_04_follow_up_detection(self):
        first = self._appointment(self.patient, self._at(11))
        first.action_start_consultation()
        first.encounter_id.diagnosis_ids = [(0, 0, {'icd_id': self.env.ref('clinic_management.icd_j06_9').id})]
        first.encounter_id.action_done()
        second = self._appointment(self.patient, self._at(11) + timedelta(days=5))
        self.assertEqual(second.appointment_type, 'follow_up')
        self.assertEqual(second._prepare_encounter_vals()['service_line_ids'][0][2]['product_id'], self.follow.id)
        late = self._appointment(self.patient, self._at(11) + timedelta(days=40))
        self.assertEqual(late.appointment_type, 'new')

    def test_05_insurance_split_and_claim(self):
        appt = self._appointment(self.insured, self._at(12))
        appt.action_start_consultation()
        enc = appt.encounter_id
        self.assertEqual(enc.insurance_policy_id, self.policy)
        enc.service_line_ids = [(0, 0, {'product_id': self.xray.id})]
        # 150 consultation + 150 x-ray = 300; insurer 80 % = 240 - co-pay 20 = 220
        self.assertAlmostEqual(enc.amount_total, 300.0)
        self.assertAlmostEqual(enc.amount_insurer, 220.0)
        self.assertAlmostEqual(enc.amount_patient, 80.0)
        enc.diagnosis_ids = [(0, 0, {'icd_id': self.env.ref('clinic_management.icd_j20_9').id})]
        enc.action_done()
        roles = {m.clinic_invoice_role: m for m in enc.invoice_ids}
        self.assertAlmostEqual(roles['patient'].amount_untaxed, 80.0)
        self.assertAlmostEqual(roles['insurer'].amount_untaxed, 220.0)
        self.assertEqual(roles['insurer'].partner_id, self.insurer)
        self.assertEqual(roles['insurer'].invoice_date, fields.Date.context_today(roles['insurer']))
        claim = self.env['clinic.insurance.claim'].create({
            'insurer_id': self.insurer.id, 'date_from': fields.Date.today() - timedelta(days=1),
            'date_to': fields.Date.today() + timedelta(days=1)})
        claim.action_load_invoices()
        self.assertEqual(claim.invoice_ids, roles['insurer'])
        claim.action_submit()
        self.assertEqual(claim.state, 'submitted')
        self.assertTrue(claim.submission_ref.startswith('NPH-SIM'))
        claim.amount_paid = 200.0
        claim.action_settle()
        self.assertAlmostEqual(claim.amount_rejected, claim.amount_total - 200.0)

    def test_06_insurance_ceiling_and_approval(self):
        self.policy.write({'max_per_visit': 100.0, 'requires_approval': True})
        appt = self._appointment(self.insured, self._at(13))
        appt.action_start_consultation()
        enc = appt.encounter_id
        enc.service_line_ids = [(0, 0, {'product_id': self.xray.id})]
        self.assertAlmostEqual(enc.amount_insurer, 80.0, msg='ceiling 100 minus co-pay 20')
        enc.diagnosis_ids = [(0, 0, {'icd_id': self.env.ref('clinic_management.icd_m54_5').id})]
        with self.assertRaises(UserError):
            enc.action_done()
        enc.approval_no = 'APP-1'
        enc.action_done()
        self.assertEqual(len(enc.invoice_ids), 2)

    def test_07_prescription_allergy(self):
        rx = self.env['clinic.prescription'].create({
            'patient_id': self.patient.id, 'doctor_id': self.doctor.id,
            'line_ids': [(0, 0, {'name': 'Augmentin 1g', 'dose': '1', 'frequency': 'twice', 'duration_days': 7})],
        })
        self.assertEqual(rx.line_ids.quantity, 14.0)
        self.assertTrue(rx.allergy_warning)
        with self.assertRaises(UserError):
            rx.action_confirm()
        rx.allergy_override = 'Tolerated before under observation'
        rx.action_confirm()
        self.assertEqual(rx.state, 'confirmed')
        self.assertTrue(rx.verify_url.endswith(rx.verify_token))
        clean = self.env['clinic.prescription'].create({
            'patient_id': self.patient.id, 'doctor_id': self.doctor.id,
            'line_ids': [(0, 0, {'name': 'Paracetamol 500', 'frequency': 'three', 'duration_days': 3})],
        })
        self.assertFalse(clean.allergy_warning)

    def test_08_lab_flow(self):
        appt = self._appointment(self.patient, self._at(14))
        appt.action_start_consultation()
        enc = appt.encounter_id
        lab = self.env['clinic.lab.request'].create({
            'patient_id': self.patient.id, 'doctor_id': self.doctor.id, 'encounter_id': enc.id,
            'line_ids': [(0, 0, {'test_id': self.cbc_test.id}), (0, 0, {'test_id': self.hgb_test.id})],
        })
        self.assertTrue(lab.name.startswith('LAB/'))
        lab.action_request()
        self.assertIn(self.cbc_test.product_id, enc.service_line_ids.product_id)
        lab.action_collect_sample()
        with self.assertRaises(UserError):
            lab.action_done()
        lab.line_ids[0].result = 'See report'
        lab.line_ids[1].result = '9.5'
        self.assertEqual(lab.line_ids[1].flag, 'low')
        lab.action_done()
        self.assertEqual(lab.state, 'done')
        self.assertEqual(lab.abnormal_count, 1)

    def test_09_package_sessions(self):
        sub = self.env['clinic.package.subscription'].create({
            'patient_id': self.patient.id, 'package_id': self.env.ref('clinic_management.package_physio_10').id})
        sub.action_activate()
        self.assertEqual(sub.state, 'active')
        self.assertEqual(sub.invoice_id.state, 'posted')
        appt = self._appointment(self.patient, self._at(15))
        appt.action_start_consultation()
        enc = appt.encounter_id
        enc.service_line_ids = [(0, 0, {'product_id': self.physio.id})]
        line = enc.service_line_ids.filtered(lambda l: l.product_id == self.physio)
        self.assertEqual(line.subscription_id, sub)
        self.assertEqual(line.patient_amount, 0.0)
        self.assertAlmostEqual(enc.amount_total, 150.0, msg='only the consultation is charged')
        self.assertEqual((sub.sessions_used, sub.sessions_left), (1, 9))

    def test_10_certificate(self):
        cert = self.env['clinic.certificate'].create({
            'patient_id': self.patient.id, 'doctor_id': self.doctor.id,
            'date_from': fields.Date.today(), 'date_to': fields.Date.today() + timedelta(days=2)})
        self.assertEqual(cert.days, 3)
        cert.action_issue()
        self.assertTrue(cert.seha_ref.startswith('PSL'))
        with self.assertRaises(UserError):
            cert.action_draft()
        with self.assertRaises(ValidationError):
            self.env['clinic.certificate'].create({
                'patient_id': self.patient.id, 'doctor_id': self.doctor.id,
                'date_from': fields.Date.today(), 'date_to': fields.Date.today() - timedelta(days=1)})

    def test_11_doctor_sees_own_patients_only(self):
        appt = self._appointment(self.patient, self._at(16))
        appt.action_start_consultation()
        enc = appt.encounter_id
        Enc2 = self.env['clinic.encounter'].with_user(self.doctor_user2)
        self.assertFalse(Enc2.search([('id', '=', enc.id)]))
        Enc1 = self.env['clinic.encounter'].with_user(self.doctor_user)
        self.assertEqual(Enc1.search([('id', '=', enc.id)]), enc)
        # once doctor 2 has an appointment with the patient, the history becomes visible
        self._appointment(self.patient, self._at(17), doctor=self.doctor2)
        self.assertEqual(Enc2.search([('id', '=', enc.id)]), enc)
        # reception cannot read clinical notes nor prescriptions
        with self.assertRaises(AccessError):
            enc.with_user(self.reception).read(['assessment'])
        with self.assertRaises(AccessError):
            self.env['clinic.prescription'].with_user(self.reception).search([])
        # but can book and check in
        appt2 = self.env['clinic.appointment'].with_user(self.reception).create({
            'patient_id': self.insured.id, 'doctor_id': self.doctor.id, 'start': self._at(18)})
        appt2.action_check_in()
        self.assertEqual(appt2.state, 'arrived')

    def test_12_crons_and_dashboard(self):
        soon = fields.Datetime.now() + timedelta(hours=3)
        appt = self._appointment(self.patient, soon.replace(second=0, microsecond=0))
        self.env['clinic.appointment']._cron_reminders()
        self.assertTrue(appt.reminder_sent)
        past = self.env['clinic.appointment'].create({
            'patient_id': self.insured.id, 'doctor_id': self.doctor2.id,
            'start': fields.Datetime.now() - timedelta(days=1), 'state': 'confirmed'})
        self.env['clinic.appointment']._cron_no_show()
        self.assertEqual(past.state, 'no_show')
        data = self.env['clinic.dashboard'].get_dashboard_data()
        self.assertIn('kpis', data)
        data = self.env['clinic.dashboard'].with_user(self.doctor_user).get_dashboard_data()
        self.assertEqual(data['doctor_name'], 'Dr. Test')

    def test_13_teleconsult_link(self):
        appt = self._appointment(self.patient, self._at(19), appointment_type='teleconsult')
        self.assertTrue(appt.video_url.startswith('https://meet.jit.si/clinic-'))


@tagged('post_install', '-at_install')
class TestClinicWebsite(HttpCase):

    def test_booking_pages(self):
        env = self.env
        doctor = env['clinic.doctor'].create({
            'name': 'Dr. Web', 'specialty_id': env.ref('clinic_management.specialty_dental').id, 'tz': 'UTC',
            'slot_duration': 30,
            'schedule_ids': [(0, 0, {'weekday': str(d), 'hour_from': 0.0, 'hour_to': 24.0}) for d in range(7)],
        })
        res = self.url_open('/clinic/book')
        self.assertEqual(res.status_code, 200)
        self.assertIn('Dentistry', res.text)
        res = self.url_open(f'/clinic/book?doctor_id={doctor.id}')
        self.assertEqual(res.status_code, 200)
        slot = doctor.get_available_slots(fields.Date.today() + timedelta(days=1))[0]
        res = self.url_open(f"/clinic/book/confirm?doctor_id={doctor.id}&start={slot['value']}")
        self.assertEqual(res.status_code, 200)
        res = self.url_open('/clinic/book/submit', data={
            'csrf_token': http_csrf(self), 'doctor_id': doctor.id, 'start': slot['value'],
            'name': 'Web Patient', 'phone': '0555555555', 'national_id': '1098765432', 'gender': 'male',
        })
        self.assertEqual(res.status_code, 200)
        appt = env['clinic.appointment'].search([('doctor_id', '=', doctor.id)])
        self.assertEqual(len(appt), 1)
        self.assertEqual((appt.source, appt.state), ('website', 'confirmed'))
        self.assertEqual(appt.patient_id.national_id, '1098765432')
        rx = env['clinic.prescription'].create({
            'patient_id': appt.patient_id.id, 'doctor_id': doctor.id,
            'line_ids': [(0, 0, {'name': 'Paracetamol'})]})
        rx.action_confirm()
        res = self.url_open(f'/clinic/verify/prescription/{rx.verify_token}')
        self.assertIn('Valid document', res.text)
        res = self.url_open('/clinic/verify/prescription/' + 'f' * 32)
        self.assertIn('Document not valid', res.text)


def http_csrf(case):
    """CSRF token of the public session used by url_open."""
    res = case.url_open('/clinic/book')
    import re
    match = re.search(r'csrf_token: "([^"]+)"', res.text) or re.search(r'name="csrf_token" value="([^"]+)"', res.text)
    return match.group(1) if match else ''


@tagged('post_install', '-at_install')
class TestClinicPortal(HttpCase):

    def test_portal_pages(self):
        env = self.env
        portal = new_test_user(env, login='clinic_portal', groups='base.group_portal', name='Portal Patient',
                               password='clinic_portal_pw1')
        patient = env['clinic.patient'].create({'partner_id': portal.partner_id.id, 'national_id': '1055555555'})
        doctor = env['clinic.doctor'].create({'name': 'Dr. Portal', 'tz': 'UTC',
                                              'specialty_id': env.ref('clinic_management.specialty_ent').id})
        rx = env['clinic.prescription'].create({'patient_id': patient.id, 'doctor_id': doctor.id,
                                                'line_ids': [(0, 0, {'name': 'Otrivin nasal spray'})]})
        rx.action_confirm()
        other = env['clinic.patient'].create({'name': 'Someone Else', 'national_id': '1066666666'})
        other_rx = env['clinic.prescription'].create({'patient_id': other.id, 'doctor_id': doctor.id,
                                                      'line_ids': [(0, 0, {'name': 'Secret'})]})
        other_rx.action_confirm()
        self.authenticate('clinic_portal', 'clinic_portal_pw1')
        res = self.url_open('/my/clinic')
        self.assertEqual(res.status_code, 200)
        self.assertIn(rx.name, res.text)
        self.assertNotIn(other_rx.name, res.text)
        res = self.url_open(f'/my/clinic/report/prescription/{other_rx.id}')
        self.assertEqual(res.status_code, 404)
        res = self.url_open('/my')
        self.assertEqual(res.status_code, 200)
