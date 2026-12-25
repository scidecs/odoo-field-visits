# -*- coding: utf-8 -*-
from odoo import fields, models

from .res_partner import count_visits, visits_action


class CrmLead(models.Model):
    _inherit = "crm.lead"

    field_visit_count = fields.Integer(
        string="Field Visits", compute="_compute_field_visit_count", groups="sales_team.group_sale_salesman")

    def _compute_field_visit_count(self):
        counts = count_visits(self, "lead_id")
        for lead in self:
            lead.field_visit_count = counts.get(lead.id, 0)

    def action_field_visits(self):
        self.ensure_one()
        return visits_action(self, [("lead_id", "=", self.id)], self.field_visit_count, {
            "default_lead_id": self.id, "default_partner_id": self.partner_id.id})
