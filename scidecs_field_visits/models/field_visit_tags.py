# -*- coding: utf-8 -*-
from odoo import fields, models


class FieldVisitPurpose(models.Model):
    _name = "field.visit.purpose"
    _description = "Visit Purpose"
    _order = "sequence, id"

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)


class FieldVisitOutcome(models.Model):
    _name = "field.visit.outcome"
    _description = "Visit Outcome"
    _order = "sequence, id"

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
