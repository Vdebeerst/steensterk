import logging
from collections import defaultdict
from odoo import api, SUPERUSER_ID

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    for company in env['res.company'].search([]):
        accounts = env['account.account'].with_company(company).search([('company_ids', 'in', company.id)])
        candidates = defaultdict(set)
        for account in accounts.filtered(lambda a: a.wa_stock_account_id):
            if account.account_type not in ('expense', 'expense_direct_cost', 'expense_depreciation'):
                continue
            account.wa_include_in_stock_valuation = True
            distribution = account.wa_analytic_distribution or {}
            for key, percentage in distribution.items():
                if key == '__update__' or percentage != 100:
                    continue
                ids = [int(i) for i in key.split(',') if i.isdigit()]
                if len(ids) == 1 and len(distribution) == 1:
                    candidates[ids[0]].add(account.wa_stock_account_id.id)
        for project_id, stocks in candidates.items():
            project = env['account.analytic.account'].with_company(company).browse(project_id).exists()
            if project and len(stocks) == 1 and not project.wa_stock_account_id and (not project.company_id or project.company_id == company):
                project.wa_stock_account_id = next(iter(stocks))
                _logger.info('Proposed stock mapping for analytic account %s; activation and start date require review.', project_id)
