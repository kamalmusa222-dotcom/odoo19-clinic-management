from odoo import api, fields, models
from odoo.exceptions import UserError


class ClinicLabRequest(models.Model):
    _name = 'clinic.lab.request'
    _description = 'Lab / Radiology Request'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'

    name = fields.Char(string='Reference', default='/', copy=False, readonly=True, index='trigram')
    category = fields.Selection([('lab', 'Laboratory'), ('radiology', 'Radiology')], default='lab',
                                required=True)
    encounter_id = fields.Many2one('clinic.encounter', string='Visit', index=True, ondelete='set null')
    patient_id = fields.Many2one('clinic.patient', required=True, index=True, tracking=True)
    partner_id = fields.Many2one(related='patient_id.partner_id', store=True)
    doctor_id = fields.Many2one('clinic.doctor', string='Requested By', required=True)
    doctor_user_id = fields.Many2one(related='doctor_id.user_id', store=True)
    date = fields.Datetime(default=fields.Datetime.now, required=True)
    priority = fields.Selection([('0', 'Routine'), ('1', 'Urgent'), ('2', 'STAT')], default='0')
    clinical_info = fields.Text(string='Clinical Information')
    line_ids = fields.One2many('clinic.lab.request.line', 'request_id', string='Tests', copy=True)
    state = fields.Selection([
        ('draft', 'Draft'), ('requested', 'Requested'), ('sample', 'Sample Collected'),
        ('in_progress', 'In Progress'), ('done', 'Result Ready'), ('cancel', 'Cancelled'),
    ], default='draft', required=True, tracking=True, copy=False)
    sample_time = fields.Datetime(readonly=True, copy=False)
    result_date = fields.Datetime(readonly=True, copy=False)
    technician_id = fields.Many2one('res.users', readonly=True, copy=False)
    report = fields.Html(string='Report / Impression')
    attachment_ids = fields.Many2many('ir.attachment', string='Result Files')
    abnormal_count = fields.Integer(compute='_compute_abnormal', store=True)
    portal_visible = fields.Boolean(string='Show in Patient Portal', default=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                code = 'clinic.radiology.request' if vals.get('category') == 'radiology' else 'clinic.lab.request'
                vals['name'] = self.env['ir.sequence'].next_by_code(code) or '/'
        return super().create(vals_list)

    @api.depends('line_ids.flag')
    def _compute_abnormal(self):
        for req in self:
            req.abnormal_count = len(req.line_ids.filtered(lambda l: l.flag in ('low', 'high', 'abnormal')))

    def action_request(self):
        _ = self.env._
        for req in self:
            if not req.line_ids:
                raise UserError(_('Add at least one test to %s.', req.name))
            req.state = 'requested'
            enc = req.encounter_id
            if enc and enc.state == 'in_progress' and not enc.invoice_ids:
                services = []
                for line in req.line_ids.filtered(lambda l: l.test_id.product_id):
                    services.append((0, 0, {'product_id': line.test_id.product_id.id, 'quantity': 1,
                                            'lab_request_id': req.id}))
                if services:
                    enc.sudo().write({'service_line_ids': services})
        return True

    def action_collect_sample(self):
        self.write({'state': 'sample', 'sample_time': fields.Datetime.now()})
        return True

    def action_start(self):
        self.write({'state': 'in_progress'})
        return True

    def action_done(self):
        _ = self.env._
        for req in self:
            if req.category == 'lab' and any(not l.result for l in req.line_ids):
                raise UserError(_('Enter all results of %s first.', req.name))
            if req.category == 'radiology' and not (req.report or req.attachment_ids):
                raise UserError(_('Write the radiology report or attach the images of %s.', req.name))
            req.write({'state': 'done', 'result_date': fields.Datetime.now(), 'technician_id': self.env.uid})
            if req.doctor_id.user_id:
                req.activity_schedule('mail.mail_activity_data_todo', user_id=req.doctor_id.user_id.id,
                                      summary=_('Results ready: %s', req.name))
            template = self.env.ref('clinic_management.mail_template_lab_ready', raise_if_not_found=False)
            if template and req.portal_visible and req.patient_id.email:
                req.message_post_with_source(template, subtype_xmlid='mail.mt_comment')
        return True

    def action_cancel(self):
        self.write({'state': 'cancel'})
        return True

    def action_draft(self):
        self.write({'state': 'draft'})
        return True


class ClinicLabRequestLine(models.Model):
    _name = 'clinic.lab.request.line'
    _description = 'Lab Test Result'
    _order = 'sequence, id'

    sequence = fields.Integer(default=10)
    request_id = fields.Many2one('clinic.lab.request', required=True, ondelete='cascade', index=True)
    test_id = fields.Many2one('clinic.lab.test', required=True)
    result = fields.Char()
    unit = fields.Char(compute='_compute_from_test', store=True, readonly=False)
    normal_range = fields.Char(compute='_compute_from_test', store=True, readonly=False)
    flag = fields.Selection([('normal', 'Normal'), ('low', 'Low'), ('high', 'High'), ('abnormal', 'Abnormal')],
                            compute='_compute_flag', store=True, readonly=False)
    note = fields.Char()

    @api.depends('test_id')
    def _compute_from_test(self):
        for line in self:
            line.unit = line.test_id.unit
            line.normal_range = line.test_id.normal_range_text

    @api.depends('result', 'test_id.range_min', 'test_id.range_max')
    def _compute_flag(self):
        for line in self:
            test = line.test_id
            if not line.result:
                line.flag = False
                continue
            try:
                value = float(line.result.replace(',', '.').strip())
            except ValueError:
                text = line.result.strip().lower()
                line.flag = 'abnormal' if text in ('positive', 'reactive', 'إيجابي', 'ايجابي', '+') else \
                    ('normal' if text in ('negative', 'non-reactive', 'سلبي', '-') else line.flag)
                continue
            if not (test.range_min or test.range_max):
                line.flag = line.flag or False
            elif value < test.range_min:
                line.flag = 'low'
            elif test.range_max and value > test.range_max:
                line.flag = 'high'
            else:
                line.flag = 'normal'
