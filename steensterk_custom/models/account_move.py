# -*- coding: utf-8 -*-

from odoo import fields, models


class AccountMove(models.Model):
    _inherit = 'account.move'

    hide_quantity = fields.Boolean(
        string='Hoeveelheden verbergen',
        default=False,
        tracking=True,
    )
