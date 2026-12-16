from odoo import api, fields, models
from odoo.exceptions import UserError

from .product_template import SERVICE_TYPES


class ClinicInsuranceServiceType(models.Model):
    """Helper so policies can list the service types they cover."""
    _name = 'clinic.service.type'
    _description = 'Clinic Service Type'
    _order = 'sequence'

    name = fields.Char(required=True, translate=True)
    code = fields.Selection(SERVICE_TYPES, required=True)
    sequence = fields.Integer(default=10)

    _code_unique = models.Constraint('UNIQUE(code)', 'Service type codes must be unique.')


class ClinicInsurancePolicy(models.Model):
    _name = 'clinic.insurance.policy'
    _description = 'Insurance Policy / Class'
    _inherit = ['mail.thread']
    _order = 'insurer_id, name'

    name = fields.Char(string='Policy / Class', required=True, tracking=True)
    insurer_id = fields.Many2one('res.partner', string='Insurance Company', required=True, tracking=True,
                                 domain=[('clinic_is_insurer', '=', True)])
    policy_number = fields.Char(string='Contract No.')
    coverage_percent = fields.Float(string='Coverage %', default=80.0, tracking=True,
                                    help='Share of covered services paid by the insurer.')
    copay_fixed = fields.Monetary(string='Fixed Co-pay per Visit', tracking=True,
                                  help='Amount the patient always pays per visit, taken from the insurer share.')
    max_per_visit = fields.Monetary(string='Insurer Ceiling per Visit', tracking=True,
                                    help='0 means no ceiling.')
    covered_type_ids = fields.Many2many('clinic.service.type', string='Covered Services',
                                        default=lambda self: self.env['clinic.service.type'].search(
                                            [('code', 'in', ('consultation', 'follow_up', 'lab', 'radiology',
                                                             'procedure'))]))
    requires_approval = fields.Boolean(string='Pre-approval for Procedures',
                                       help='Procedures and radiology need an approval number before billing.')
    date_end = fields.Date(string='Contract End')
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company)
    currency_id = fields.Many2one('res.currency', default=lambda self: self.env.company.currency_id,
                                  required=True)
    patient_count = fields.Integer(compute='_compute_patient_count')
    active = fields.Boolean(default=True)

    @api.depends('name', 'insurer_id')
    def _compute_display_name(self):
        for policy in self:
            policy.display_name = f'{policy.insurer_id.name} - {policy.name}' if policy.insurer_id else policy.name

    def _compute_patient_count(self):
        counts = dict(self.env['clinic.patient']._read_group(
            [('insurance_policy_id', 'in', self.ids)], ['insurance_policy_id'], ['__count']))
        for policy in self:
            policy.patient_count = counts.get(policy, 0)

    def covers(self, service_type):
        self.ensure_one()
        return service_type in self.covered_type_ids.mapped('code')

    def compute_split(self, lines):
        """Split amounts between insurer and patient.

        :param lines: list of (key, service_type, amount)
        :return: dict key -> insurer amount, and total insurer amount
        """
        self.ensure_one()
        covered = [(k, a) for k, t, a in lines if self.covers(t) and a > 0]
        base = sum(a for __, a in covered)
        insurer_total = base * (self.coverage_percent or 0.0) / 100.0
        if self.max_per_visit:
            insurer_total = min(insurer_total, self.max_per_visit)
        insurer_total = max(insurer_total - (self.copay_fixed or 0.0), 0.0)
        insurer_total = self.currency_id.round(insurer_total)
        result = {}
        allocated = 0.0
        for i, (key, amount) in enumerate(covered):
            if i == len(covered) - 1:
                share = insurer_total - allocated
            else:
                share = self.currency_id.round(insurer_total * amount / base) if base else 0.0
            allocated += share
            result[key] = share
        return result, insurer_total


class ClinicInsuranceClaim(models.Model):
    _name = 'clinic.insurance.claim'
    _description = 'Insurance Claim'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date_to desc, id desc'

    name = fields.Char(default='/', copy=False, readonly=True)
    insurer_id = fields.Many2one('res.partner', string='Insurance Company', required=True, tracking=True,
                                 domain=[('clinic_is_insurer', '=', True)])
    date_from = fields.Date(required=True, default=lambda self: fields.Date.context_today(self).replace(day=1))
    date_to = fields.Date(required=True, default=fields.Date.context_today)
    invoice_ids = fields.One2many('account.move', 'clinic_claim_id', string='Insurer Invoices')
    invoice_count = fields.Integer(compute='_compute_invoice_count')
    amount_total = fields.Monetary(compute='_compute_amounts', store=True)
    amount_paid = fields.Monetary(string='Amount Approved / Paid', tracking=True)
    amount_rejected = fields.Monetary(compute='_compute_rejected', store=True)
    state = fields.Selection([
        ('draft', 'Draft'),
        ('submitted', 'Submitted'),
        ('paid', 'Settled'),
        ('rejected', 'Rejected'),
    ], default='draft', required=True, tracking=True)
    submission_ref = fields.Char(string='NPHIES Batch Ref.', copy=False, readonly=True)
    notes = fields.Text()
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    currency_id = fields.Many2one(related='company_id.currency_id')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                vals['name'] = self.env['ir.sequence'].next_by_code('clinic.insurance.claim') or '/'
        return super().create(vals_list)

    def _compute_invoice_count(self):
        for claim in self:
            claim.invoice_count = len(claim.invoice_ids)

    @api.depends('invoice_ids.amount_total')
    def _compute_amounts(self):
        for claim in self:
            claim.amount_total = sum(claim.invoice_ids.mapped('amount_total'))

    @api.depends('amount_total', 'amount_paid', 'state')
    def _compute_rejected(self):
        for claim in self:
            claim.amount_rejected = claim.amount_total - claim.amount_paid if claim.state == 'paid' else 0.0

    def action_load_invoices(self):
        for claim in self:
            if claim.state != 'draft':
                raise UserError(self.env._('Only draft claims can be reloaded.'))
            invoices = self.env['account.move'].search([
                ('move_type', '=', 'out_invoice'),
                ('state', '=', 'posted'),
                ('clinic_invoice_role', '=', 'insurer'),
                ('partner_id', '=', claim.insurer_id.id),
                ('invoice_date', '>=', claim.date_from),
                ('invoice_date', '<=', claim.date_to),
                ('company_id', '=', claim.company_id.id),
                '|', ('clinic_claim_id', '=', False), ('clinic_claim_id', '=', claim.id),
            ])
            claim.invoice_ids.filtered(lambda m: m not in invoices).clinic_claim_id = False
            invoices.clinic_claim_id = claim
        return True

    def action_submit(self):
        _ = self.env._
        for claim in self:
            if not claim.invoice_ids:
                raise UserError(_('Load the insurer invoices before submitting the claim.'))
            ref = f'NPH-SIM-{claim.id:06d}' if claim.company_id.clinic_simulation_mode else False
            claim.write({'state': 'submitted', 'submission_ref': ref})
            claim.message_post(body=_('Claim submitted (%(mode)s). Reference: %(ref)s',
                                      mode=_('simulation') if ref else _('manual'), ref=ref or '-'))

    def action_settle(self):
        for claim in self:
            if not claim.amount_paid:
                claim.amount_paid = claim.amount_total
            claim.state = 'paid'

    def action_reject(self):
        self.write({'state': 'rejected', 'amount_paid': 0.0})

    def action_draft(self):
        self.write({'state': 'draft', 'submission_ref': False})

    def action_view_invoices(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('account.action_move_out_invoice_type')
        action['domain'] = [('id', 'in', self.invoice_ids.ids)]
        action['context'] = {'create': False}
        return action
