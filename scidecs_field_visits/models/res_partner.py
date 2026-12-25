# -*- coding: utf-8 -*-
from odoo import fields, models


def count_visits(records, field):
    """Visits the user may see, per lead or customer."""
    groups = records.env["field.visit"]._read_group([(field, "in", records.ids)], [field], ["__count"])
    return {record.id: count for record, count in groups}


def visits_action(record, domain, count, context):
    """The visits of a record, or straight to a new visit when there are none."""
    action = {
        "type": "ir.actions.act_window",
        "name": record.env._("Field Visits"),
        "res_model": "field.visit",
        "view_mode": "list,kanban,form,calendar",
        "domain": domain,
        "context": context,
    }
    if not count:
        action.update(view_mode="form", views=[(False, "form")], name=record.env._("Plan a Visit"))
    return action


class ResPartner(models.Model):
    _inherit = "res.partner"

    field_visit_count = fields.Integer(
        string="Field Visits", compute="_compute_field_visit_count", groups="sales_team.group_sale_salesman")

    def _compute_field_visit_count(self):
        counts = count_visits(self, "partner_id")
        for partner in self:
            partner.field_visit_count = counts.get(partner.id, 0)

    def action_field_visits(self):
        self.ensure_one()
        return visits_action(self, [("partner_id", "=", self.id)], self.field_visit_count, {
            "default_partner_id": self.id})
