from odoo import fields, models
from odoo.exceptions import AccessError


class DocumentsDocument(models.Model):
    _inherit = "documents.document"

    wa_desktop_lock_uid = fields.Many2one("res.users", copy=False, readonly=True)
    wa_desktop_lock_date = fields.Datetime(copy=False, readonly=True)
    wa_desktop_lock_token = fields.Char(copy=False, readonly=True)
    wa_desktop_lock_machine = fields.Char(copy=False, readonly=True)

    def action_wa_unlock_documents(self):
        if not self.env.user.has_group("documents.group_documents_manager"):
            raise AccessError("Only Documents administrators can unlock documents.")

        self.check_access("write")

        self.sudo().write({
            "wa_desktop_lock_uid": False,
            "wa_desktop_lock_date": False,
            "wa_desktop_lock_token": False,
            "wa_desktop_lock_machine": False,
        })
        