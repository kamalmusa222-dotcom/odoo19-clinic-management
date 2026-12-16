from dateutil.relativedelta import relativedelta

from odoo import api, fields, models
from odoo.exceptions import UserError


class ClinicPackage(models.Model):
    _name = 'clinic.package'
    _description = 'Treatment Package'
    _order = 'name'

    name = fields.Char(required=True, translate=True)
    product_id = fields.Many2one('product.product', string='Billing Product', required=True,
                                 domain=[('clinic_service_type', '=', 'package')])
    price = fields.Float(related='product_id.lst_price', readonly=False)
    service_product_ids = fields.Many2many('product.product', string='Covered Services', required=True,
                                           help='Services consumed from the package during visits.')
    sessions = fields.Integer(default=6, required=True)
    validity_months = fields.Integer(string='Valid for (months)', default=6)
    description = fields.Text(translate=True)
    active = fields.Boolean(default=True)


class ClinicPackageSubscription(models.Model):
    _name = 'clinic.package.subscription'
    _description = 'Patient Treatment Package'
    _inherit = ['mail.thread']
    _order = 'date_start desc, id desc'

    name = fields.Char(default='/', copy=False, readonly=True)
    patient_id = fields.Many2one('clinic.patient', required=True, index=True, tracking=True)
    package_id = fields.Many2one('clinic.package', required=True, tracking=True)
    date_start = fields.Date(required=True, default=fields.Date.context_today)
    date_end = fields.Date(compute='_compute_date_end', store=True, readonly=False)
    sessions_total = fields.Integer(compute='_compute_sessions_total', store=True, readonly=False)
    usage_ids = fields.One2many('clinic.encounter.service', 'subscription_id', string='Session Usage')
    sessions_used = fields.Integer(compute='_compute_usage', store=True)
    sessions_left = fields.Integer(compute='_compute_usage', store=True)
    progress = fields.Float(compute='_compute_usage', store=True)
    invoice_id = fields.Many2one('account.move', copy=False, readonly=True)
    state = fields.Selection([
        ('draft', 'Draft'), ('active', 'Active'), ('done', 'Completed'), ('expired', 'Expired'),
        ('cancel', 'Cancelled'),
    ], default='draft', required=True, tracking=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                vals['name'] = self.env['ir.sequence'].next_by_code('clinic.package.subscription') or '/'
        return super().create(vals_list)

    @api.depends('date_start', 'package_id.validity_months')
    def _compute_date_end(self):
        for sub in self:
            months = sub.package_id.validity_months
            sub.date_end = sub.date_start + relativedelta(months=months) if sub.date_start and months else False

    @api.depends('package_id')
    def _compute_sessions_total(self):
        for sub in self:
            sub.sessions_total = sub.package_id.sessions

    @api.depends('usage_ids.encounter_id.state', 'sessions_total')
    def _compute_usage(self):
        for sub in self:
            used = len(sub.usage_ids.filtered(lambda u: u.encounter_id.state != 'cancel'))
            sub.sessions_used = used
            sub.sessions_left = max(sub.sessions_total - used, 0)
            sub.progress = (used / sub.sessions_total * 100.0) if sub.sessions_total else 0.0

    def action_activate(self):
        _ = self.env._
        for sub in self:
            if sub.state != 'draft':
                continue
            if not sub.invoice_id:
                move = self.env['account.move'].create({
                    'move_type': 'out_invoice',
                    'partner_id': sub.patient_id.partner_id.id,
                    'invoice_origin': sub.name,
                    'clinic_invoice_role': 'patient',
                    'clinic_patient_id': sub.patient_id.id,
                    'invoice_line_ids': [(0, 0, {'product_id': sub.package_id.product_id.id, 'quantity': 1,
                                                 'name': _('%(pkg)s (%(n)s sessions)', pkg=sub.package_id.name,
                                                           n=sub.sessions_total)})],
                })
                move.action_post()
                sub.invoice_id = move
            sub.state = 'active'

    def action_cancel(self):
        for sub in self:
            if sub.sessions_used:
                raise UserError(self.env._('Sessions were already used from %s.', sub.name))
            sub.state = 'cancel'

    def _check_completion(self):
        today = fields.Date.context_today(self)
        for sub in self.filtered(lambda s: s.state == 'active'):
            if sub.sessions_left <= 0:
                sub.state = 'done'
            elif sub.date_end and sub.date_end < today:
                sub.state = 'expired'

    @api.model
    def _find_for(self, patient, product, on_date=None):
        on_date = on_date or fields.Date.context_today(self)
        subs = self.search([('patient_id', '=', patient.id), ('state', '=', 'active'),
                            ('package_id.service_product_ids', 'in', product.ids)], order='date_start')
        return subs.filtered(lambda s: s.sessions_left > 0 and (not s.date_end or s.date_end >= on_date))[:1]

    def action_view_invoice(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'res_model': 'account.move', 'view_mode': 'form',
                'res_id': self.invoice_id.id}
