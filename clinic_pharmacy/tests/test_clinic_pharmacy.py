from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestClinicPharmacy(TransactionCase):

    def test_prescription_reaches_pharmacy(self):
        env = self.env
        ref = env.ref
        amox = env['product.template'].create({
            'name': 'Amoxil 500', 'is_medicine': True, 'drug_class': 'rx', 'list_price': 20.0,
            'ingredient_line_ids': [(0, 0, {'ingredient_id': ref('pharmacy_management.ingredient_amoxicillin').id,
                                            'strength': 500, 'strength_uom': 'mg'})],
        }).product_variant_id
        panadol = env['product.template'].create({
            'name': 'Panadol 500', 'is_medicine': True, 'drug_class': 'otc', 'list_price': 8.0,
            'ingredient_line_ids': [(0, 0, {'ingredient_id': ref('pharmacy_management.ingredient_paracetamol').id,
                                            'strength': 500, 'strength_uom': 'mg'})],
        }).product_variant_id
        doctor = env['clinic.doctor'].create({'name': 'Dr. Bridge', 'license_no': 'L-77',
                                              'specialty_id': ref('clinic_management.specialty_general').id})
        patient = env['clinic.patient'].create({
            'name': 'Bridge Patient', 'national_id': '1011112222', 'gender': 'female',
            'allergy_ids': [(6, 0, ref('clinic_management.allergy_penicillin').ids)]})
        rx = env['clinic.prescription'].create({
            'patient_id': patient.id, 'doctor_id': doctor.id,
            'line_ids': [(0, 0, {'product_id': panadol.id, 'frequency': 'three', 'duration_days': 3}),
                         (0, 0, {'name': 'Rest and fluids'})],
        })
        rx.action_confirm()
        pharm = rx.pharmacy_prescription_id
        self.assertTrue(pharm)
        self.assertEqual(pharm.source, 'clinic')
        self.assertEqual(pharm.line_ids.product_id, panadol, 'free-text lines stay in the clinic')
        self.assertEqual(pharm.line_ids.qty_prescribed, 9.0)
        self.assertTrue(pharm.patient_id.is_patient)
        self.assertEqual(pharm.patient_id.patient_national_id, '1011112222')
        self.assertTrue(pharm.doctor_id.is_doctor)
        self.assertEqual(pharm.doctor_id.doctor_license_no, 'L-77')
        # allergy found through the active ingredient even if the trade name does not say it
        rx2 = env['clinic.prescription'].create({
            'patient_id': patient.id, 'doctor_id': doctor.id,
            'line_ids': [(0, 0, {'product_id': amox.id, 'name': 'Brand X 500'})],
        })
        self.assertTrue(rx2.allergy_warning)
