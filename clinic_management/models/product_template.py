from odoo import fields, models

SERVICE_TYPES = [
    ('consultation', 'Consultation'),
    ('follow_up', 'Follow-up'),
    ('procedure', 'Procedure'),
    ('lab', 'Laboratory'),
    ('radiology', 'Radiology'),
    ('medicine', 'Medicine'),
    ('package', 'Treatment Package'),
    ('other', 'Other'),
]


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    clinic_service_type = fields.Selection(SERVICE_TYPES, string='Clinic Service Type')
    clinic_allergy_ids = fields.Many2many('clinic.allergy', string='Allergens',
                                          help='Patients allergic to these get an alert when it is prescribed.')
