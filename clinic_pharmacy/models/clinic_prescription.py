from odoo import api, fields, models


class PharmacyPrescription(models.Model):
    _inherit = 'pharmacy.prescription'

    source = fields.Selection(selection_add=[('clinic', 'Clinic')], ondelete={'clinic': 'set default'})
    clinic_prescription_id = fields.Many2one('clinic.prescription', string='Clinic Prescription', readonly=True,
                                             copy=False, index='btree_not_null')


class ClinicPrescription(models.Model):
    _inherit = 'clinic.prescription'

    pharmacy_prescription_id = fields.Many2one('pharmacy.prescription', string='Pharmacy Prescription',
                                               readonly=True, copy=False)
    pharmacy_state = fields.Selection(related='pharmacy_prescription_id.state', string='Pharmacy Status')

    def action_confirm(self):
        res = super().action_confirm()
        for rx in self.filtered(lambda r: r.state == 'confirmed' and not r.pharmacy_prescription_id):
            rx.sudo()._send_to_pharmacy()
        return res

    def _pharmacy_patient_partner(self):
        patient = self.patient_id
        partner = patient.partner_id
        vals = {'is_patient': True}
        if not partner.patient_national_id and patient.national_id:
            vals['patient_national_id'] = patient.national_id
        if not partner.patient_birthdate and patient.birthdate:
            vals['patient_birthdate'] = patient.birthdate
        if not partner.patient_gender and patient.gender:
            vals['patient_gender'] = patient.gender
        if patient.is_pregnant:
            vals['patient_is_pregnant'] = True
        partner.write(vals)
        return partner

    def _pharmacy_doctor_partner(self):
        doctor = self.doctor_id
        if not doctor.partner_id:
            doctor.partner_id = self.env['res.partner'].create({
                'name': doctor.name, 'phone': doctor.phone, 'email': doctor.email,
            })
        doctor.partner_id.write({
            'is_doctor': True,
            'doctor_license_no': doctor.license_no,
            'doctor_specialty': doctor.specialty_id.name,
            'doctor_facility': self.company_id.name,
        })
        return doctor.partner_id

    def _send_to_pharmacy(self):
        """Create the pharmacy prescription for lines that use a pharmacy medicine."""
        self.ensure_one()
        lines = self.line_ids.filtered(lambda l: l.product_id.is_medicine)
        if not lines:
            return False
        frequencies = {key for key, __ in self.env['pharmacy.prescription.line']._fields['frequency'].selection}
        pharmacy_rx = self.env['pharmacy.prescription'].create({
            'patient_id': self._pharmacy_patient_partner().id,
            'doctor_id': self._pharmacy_doctor_partner().id,
            'date': fields.Date.context_today(self),
            'diagnosis': self.diagnosis,
            'source': 'clinic',
            'clinic_prescription_id': self.id,
            'company_id': self.company_id.id,
            'line_ids': [(0, 0, {
                'product_id': line.product_id.id,
                'dose': line.dose,
                'frequency': line.frequency if line.frequency in frequencies else 'other',
                'duration_days': line.duration_days,
                'instructions': line.instructions,
                'qty_prescribed': max(line.quantity, 1.0),
            }) for line in lines],
        })
        pharmacy_rx.action_check_safety()
        self.pharmacy_prescription_id = pharmacy_rx
        self.message_post(body=self.env._('Sent to the pharmacy as %s.', pharmacy_rx.name))
        return pharmacy_rx

    def action_open_pharmacy_prescription(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': 'pharmacy.prescription', 'view_mode': 'form',
                'res_id': self.pharmacy_prescription_id.id}


class ClinicPrescriptionLine(models.Model):
    _inherit = 'clinic.prescription.line'

    product_id = fields.Many2one(domain=['|', ('clinic_service_type', '=', 'medicine'), ('is_medicine', '=', True)])

    @api.depends('name', 'product_id', 'prescription_id.patient_id.allergy_ids')
    def _compute_allergy_warning(self):
        """Also match the active ingredients of pharmacy medicines against the allergy keywords."""
        super()._compute_allergy_warning()
        _ = self.env._
        for line in self.filtered(lambda l: not l.allergy_warning and l.product_id.is_medicine):
            ingredients = ' '.join(line.product_id.ingredient_line_ids.ingredient_id.mapped('name')).lower()
            if not ingredients:
                continue
            hits = line.prescription_id.patient_id.allergy_ids.filtered(
                lambda a: any(word in ingredients for word in a._keyword_list()))
            if hits:
                line.allergy_warning = _('%(med)s: patient is allergic to %(allergy)s', med=line.name,
                                         allergy=', '.join(hits.mapped('name')))
