from odoo import _, fields, models
from odoo.exceptions import UserError


class AnalyticAccount(models.Model):
    _inherit = 'account.analytic.account'

    wa_stock_account_id = fields.Many2one('account.account', string='Project Stock Account', company_dependent=True)
    wa_stock_start_date = fields.Date(string='Stock Calculation Start', company_dependent=True)
    wa_stock_enabled = fields.Boolean(string='Stock Valuation Enabled', company_dependent=True)

    def action_wa_stock_update(self):
        if not self.env.user.has_group('account.group_account_manager'):
            raise UserError(_('Accounting manager access is required.'))
        if not self:
            raise UserError(_('Select at least one project.'))
        return {
            'type': 'ir.actions.act_window', 'name': _('Update Stock Valuation'),
            'res_model': 'wa.stock.transfer.wizard', 'view_mode': 'form', 'target': 'new',
            'context': dict(self.env.context, default_project_ids=self.ids),
        }


class ResCompany(models.Model):
    _inherit = 'res.company'

    wa_stock_journal_id = fields.Many2one('account.journal', string='Stock Valuation Journal', check_company=True)
    wa_stock_counterpart_account_id = fields.Many2one('account.account', string='Stock Variation Account', check_company=True)


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    wa_stock_journal_id = fields.Many2one(related='company_id.wa_stock_journal_id', readonly=False)
    wa_stock_counterpart_account_id = fields.Many2one(related='company_id.wa_stock_counterpart_account_id', readonly=False)
