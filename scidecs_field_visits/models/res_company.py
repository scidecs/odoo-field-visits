# -*- coding: utf-8 -*-
from odoo import _
from odoo import api, fields, models
from odoo.exceptions import ValidationError


class ResCompany(models.Model):
    _inherit = "res.company"

    field_visit_retention_days = fields.Integer(
        string="Delete Visit Locations After (days)", default=90,
        help="Coordinates, accuracy and distance are erased this many days after the visit. "
             "The visit, its times and notes stay. 0 keeps the locations.")
    field_visit_radius = fields.Integer(
        string="Near the Customer (metres)", default=500,
        help="A check-in farther than this from the customer's position is marked Far, "
             "after allowing for the accuracy the phone reported.")
    field_visit_map = fields.Selection(
        [("google", "Google Maps"), ("osm", "OpenStreetMap")], string="Open Maps In", default="google", required=True,
        help="Map links open this website when someone clicks them. Nothing is sent to it before the click.")

    @api.constrains("field_visit_retention_days", "field_visit_radius")
    def _check_field_visit_settings(self):
        for company in self:
            if company.field_visit_retention_days < 0:
                raise ValidationError(_("The number of days to keep visit locations can't be negative."))
            if company.field_visit_radius < 1:
                raise ValidationError(_("The distance that counts as near the customer must be at least 1 metre."))


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    field_visit_retention_days = fields.Integer(related="company_id.field_visit_retention_days", readonly=False)
    field_visit_radius = fields.Integer(related="company_id.field_visit_radius", readonly=False)
    field_visit_map = fields.Selection(related="company_id.field_visit_map", readonly=False)
