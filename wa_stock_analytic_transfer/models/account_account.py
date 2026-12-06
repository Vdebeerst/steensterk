from odoo import fields, models


class AccountAccount(models.Model):
    _inherit = 'account.account'

    wa_stock_account_id = fields.Many2one('account.account', string='Legacy Stock Transfer Account', company_dependent=True)
    wa_include_in_stock_valuation = fields.Boolean(string='Include in Stock Valuation', company_dependent=True)
