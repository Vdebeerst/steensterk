import calendar
from datetime import date

from odoo import _, api, fields, models, Command
from odoo.exceptions import UserError


class StockTransferWizard(models.TransientModel):
    _name = 'wa.stock.transfer.wizard'
    _description = 'Update Stock Valuation'

    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    month = fields.Date(string='Month', required=True, default=lambda self: fields.Date.context_today(self).replace(day=1))
    project_ids = fields.Many2many('account.analytic.account', string='Projects', required=True)
    journal_id = fields.Many2one('account.journal', string='Stock Valuation Journal', required=True, default=lambda self: self.env.company.wa_stock_journal_id)
    counterpart_account_id = fields.Many2one('account.account', string='Stock Variation Account', required=True, default=lambda self: self.env.company.wa_stock_counterpart_account_id)
    currency_id = fields.Many2one(related='company_id.currency_id')
    preview_ids = fields.One2many('wa.stock.transfer.preview', 'wizard_id', string='Preview', readonly=True)
    total_amount = fields.Monetary(string='Net Stock Correction', compute='_compute_total')
    preview_ready = fields.Boolean(readonly=True)

    @api.depends('preview_ids.difference')
    def _compute_total(self):
        for wizard in self:
            wizard.total_amount = sum(wizard.preview_ids.mapped('difference'))

    @api.onchange('company_id')
    def _onchange_company_id(self):
        self.journal_id = self.company_id.wa_stock_journal_id
        self.counterpart_account_id = self.company_id.wa_stock_counterpart_account_id

    @api.onchange('company_id', 'month', 'project_ids', 'journal_id', 'counterpart_account_id')
    def _invalidate_preview(self):
        self.preview_ready = False
        self.preview_ids = [Command.clear()]

    def _calculate(self):
        self.ensure_one()
        company = self.company_id
        if not self.env.user.has_group('account.group_account_manager') or company not in self.env.companies:
            raise UserError(_('Accounting manager access is required.'))
        if self.journal_id.company_id != company or self.journal_id.type != 'general':
            raise UserError(_('Select a miscellaneous journal of the selected company.'))
        if company not in self.counterpart_account_id.company_ids:
            raise UserError(_('The stock variation account is not available for the selected company.'))
        end = date(self.month.year, self.month.month, calendar.monthrange(self.month.year, self.month.month)[1])
        projects = self.project_ids.with_company(company)
        if not projects:
            raise UserError(_('Select at least one project.'))
        accounts = self.env['account.account'].with_company(company).search([('company_ids', 'in', company.id)])
        eligible = accounts.filtered(lambda a: a.wa_include_in_stock_valuation and a.account_type in ('expense', 'expense_direct_cost', 'expense_depreciation') and a != self.counterpart_account_id)
        if not eligible:
            raise UserError(_('Configure the eligible expense accounts first.'))
        aml = self.env['account.move.line'].with_company(company)
        rows = []
        used = set()
        for project in projects:
            stock = project.wa_stock_account_id
            start = project.wa_stock_start_date
            if not project.wa_stock_enabled or not stock or not start or start > end or (project.company_id and project.company_id != company):
                raise UserError(_('Check stock configuration for project %s.') % project.display_name)
            if stock.id in used or stock == self.counterpart_account_id or company not in stock.company_ids or stock.account_type != 'asset_current':
                raise UserError(_('Invalid or shared stock account for project %s.') % project.display_name)
            used.add(stock.id)
            others = self.env['account.analytic.account'].with_company(company).search([('id', '!=', project.id), ('company_id', 'in', [False, company.id])]).filtered(lambda a: a.wa_stock_enabled and a.wa_stock_account_id == stock)
            if others:
                raise UserError(_('Invalid or shared stock account for project %s.') % project.display_name)
            base = [('company_id', '=', company.id), ('date', '>=', start), ('date', '<=', end)]
            if aml.search_count(base + [('account_id', '=', stock.id), ('move_id.state', '=', 'draft')]):
                raise UserError(_('A draft stock entry already exists for project %s. Review it first.') % project.display_name)
            lines = aml.search(base + [('move_id.state', '=', 'posted'), ('account_id', 'in', eligible.ids), ('analytic_distribution', 'in', [project.id])])
            costs = 0.0
            for line in lines:
                percentage = sum(value for key, value in (line.analytic_distribution or {}).items() if key != '__update__' and str(project.id) in key.split(','))
                costs += line.balance * percentage / 100.0
            # All journals are included, including historical manual stock entries.
            stock_lines = aml.search(base + [('move_id.state', '=', 'posted'), ('account_id', '=', stock.id)])
            booked = sum(stock_lines.mapped('balance'))
            currency = company.currency_id
            costs, booked = currency.round(costs), currency.round(booked)
            rows.append(dict(project_id=project.id, stock_account_id=stock.id, costs=costs, booked=booked, difference=currency.round(costs-booked)))
        return end, rows

    def action_preview(self):
        self.ensure_one()
        end, rows = self._calculate()
        self.write({'preview_ids': [Command.clear()] + [Command.create(row) for row in rows], 'preview_ready': True})
        return self._reopen()

    def _reopen(self):
        return {'type': 'ir.actions.act_window', 'res_model': self._name, 'res_id': self.id, 'view_mode': 'form', 'target': 'new'}

    def action_create_move(self):
        self.ensure_one()
        if not self.preview_ready:
            raise UserError(_('Calculate the preview first.'))
        # Serialize correction creation per company until the transaction commits.
        self.env.cr.execute('SELECT id FROM res_company WHERE id = %s FOR UPDATE', [self.company_id.id])
        end, rows = self._calculate()
        old = {r.project_id.id: (r.stock_account_id.id, r.costs, r.booked, r.difference) for r in self.preview_ids}
        new = {r['project_id']: (r['stock_account_id'], r['costs'], r['booked'], r['difference']) for r in rows}
        if old != new:
            raise UserError(_('The amounts have changed. Calculate the preview again.'))
        commands = []
        for row in rows:
            amount = row['difference']
            if self.currency_id.is_zero(amount):
                continue
            project = self.env['account.analytic.account'].browse(row['project_id'])
            common = {'name': _('Stock correction %s - %s') % (end.strftime('%Y-%m'), project.display_name), 'analytic_distribution': {str(project.id): 100.0}}
            commands.extend([Command.create(dict(common, account_id=row['stock_account_id'], debit=max(amount, 0), credit=max(-amount, 0))), Command.create(dict(common, account_id=self.counterpart_account_id.id, debit=max(-amount, 0), credit=max(amount, 0)))])
        if not commands:
            raise UserError(_('No stock correction is required.'))
        move = self.env['account.move'].with_company(self.company_id).create({'move_type': 'entry', 'company_id': self.company_id.id, 'journal_id': self.journal_id.id, 'date': end, 'ref': _('Stock correction %s') % end.strftime('%Y-%m'), 'line_ids': commands})
        if move.date != end:
            raise UserError(_('The requested accounting date is not available.'))
        return {'type': 'ir.actions.act_window', 'res_model': 'account.move', 'res_id': move.id, 'view_mode': 'form', 'target': 'current'}


class StockTransferPreview(models.TransientModel):
    _name = 'wa.stock.transfer.preview'
    _description = 'Stock Valuation Preview'

    wizard_id = fields.Many2one('wa.stock.transfer.wizard', required=True, ondelete='cascade')
    currency_id = fields.Many2one(related='wizard_id.currency_id')
    project_id = fields.Many2one('account.analytic.account', required=True)
    stock_account_id = fields.Many2one('account.account', required=True)
    costs = fields.Monetary(string='Eligible Costs')
    booked = fields.Monetary(string='Booked Stock')
    difference = fields.Monetary(string='Correction')
