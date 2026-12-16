from odoo import api, fields, models


class ClinicSpecialty(models.Model):
    _name = 'clinic.specialty'
    _description = 'Medical Specialty'
    _order = 'sequence, name'

    name = fields.Char(required=True, translate=True)
    code = fields.Char()
    sequence = fields.Integer(default=10)
    color = fields.Integer()
    icon = fields.Char(default='fa-stethoscope', help='Font Awesome icon shown on the booking page.')
    description = fields.Text(translate=True)
    website_published = fields.Boolean(string='Bookable Online', default=True)
    doctor_ids = fields.One2many('clinic.doctor', 'specialty_id')
    doctor_count = fields.Integer(compute='_compute_doctor_count')
    active = fields.Boolean(default=True)

    def _compute_doctor_count(self):
        counts = dict(self.env['clinic.doctor']._read_group(
            [('specialty_id', 'in', self.ids)], ['specialty_id'], ['__count']))
        for specialty in self:
            specialty.doctor_count = counts.get(specialty, 0)


class ClinicRoom(models.Model):
    _name = 'clinic.room'
    _description = 'Clinic Room'
    _order = 'sequence, name'

    name = fields.Char(required=True)
    sequence = fields.Integer(default=10)
    room_type = fields.Selection([
        ('consultation', 'Consultation'),
        ('procedure', 'Procedure'),
        ('lab', 'Laboratory'),
        ('radiology', 'Radiology'),
        ('triage', 'Triage / Vitals'),
    ], default='consultation', required=True)
    specialty_id = fields.Many2one('clinic.specialty')
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company)
    active = fields.Boolean(default=True)


class ClinicAllergy(models.Model):
    _name = 'clinic.allergy'
    _description = 'Allergy'
    _order = 'category, name'

    name = fields.Char(required=True, translate=True)
    category = fields.Selection([
        ('drug', 'Drug'),
        ('food', 'Food'),
        ('environment', 'Environmental'),
        ('other', 'Other'),
    ], default='drug', required=True)
    keywords = fields.Char(
        help='Comma separated words. A prescribed medicine whose name contains one of them raises an alert, '
             'e.g. "penicillin, amoxicillin, ampicillin".')
    active = fields.Boolean(default=True)

    def _keyword_list(self):
        self.ensure_one()
        words = [w.strip().lower() for w in (self.keywords or '').split(',') if w.strip()]
        return words or [self.name.lower()]


class ClinicIcd(models.Model):
    _name = 'clinic.icd'
    _description = 'ICD-10 Diagnosis Code'
    _order = 'code'
    _rec_names_search = ['code', 'name', 'name_ar']

    code = fields.Char(required=True, index=True)
    name = fields.Char(string='Description', required=True)
    name_ar = fields.Char(string='Arabic Description')
    chapter = fields.Char()
    is_chronic = fields.Boolean(string='Chronic Disease')
    active = fields.Boolean(default=True)

    _code_unique = models.Constraint('UNIQUE(code)', 'The ICD code must be unique.')

    @api.depends('code', 'name', 'name_ar')
    def _compute_display_name(self):
        lang = self.env.lang or ''
        for icd in self:
            label = icd.name_ar if lang.startswith('ar') and icd.name_ar else icd.name
            icd.display_name = f'{icd.code} - {label}'


class ClinicLabTest(models.Model):
    _name = 'clinic.lab.test'
    _description = 'Lab / Radiology Test'
    _order = 'category, sequence, name'

    name = fields.Char(required=True, translate=True)
    code = fields.Char()
    sequence = fields.Integer(default=10)
    category = fields.Selection([('lab', 'Laboratory'), ('radiology', 'Radiology')],
                                default='lab', required=True)
    product_id = fields.Many2one('product.product', string='Billing Service',
                                 domain=[('clinic_service_type', 'in', ('lab', 'radiology'))])
    unit = fields.Char()
    range_min = fields.Float(string='Normal Min')
    range_max = fields.Float(string='Normal Max')
    normal_range_text = fields.Char(string='Normal Range', compute='_compute_normal_range_text', store=True,
                                    readonly=False)
    sample_type = fields.Selection([
        ('blood', 'Blood'), ('urine', 'Urine'), ('stool', 'Stool'), ('swab', 'Swab'), ('none', 'None'),
    ], default='blood')
    active = fields.Boolean(default=True)

    @api.depends('range_min', 'range_max', 'unit')
    def _compute_normal_range_text(self):
        for test in self:
            if test.range_min or test.range_max:
                test.normal_range_text = f'{test.range_min:g} - {test.range_max:g} {test.unit or ""}'.strip()
            elif not test.normal_range_text:
                test.normal_range_text = False
