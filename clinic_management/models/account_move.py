from odoo import fields, models


class AccountMove(models.Model):
    _inherit = 'account.move'

    clinic_encounter_id = fields.Many2one('clinic.encounter', string='Clinic Visit', index='btree_not_null',
                                          copy=False, readonly=True)
    clinic_patient_id = fields.Many2one('clinic.patient', string='Patient', index='btree_not_null', copy=False)
    clinic_invoice_role = fields.Selection([('patient', 'Patient Share'), ('insurer', 'Insurer Share')],
                                           string='Clinic Billing', copy=False)
    clinic_claim_id = fields.Many2one('clinic.insurance.claim', string='Insurance Claim', copy=False,
                                      index='btree_not_null')
