# -*- coding: utf-8 -*-
from odoo import _
import pytz

from odoo import fields, models


class CalendarEvent(models.Model):
    _inherit = "calendar.event"

    def _field_visit_schedule(self, user):
        """(date, time) of the meeting in the salesperson's time zone."""
        self.ensure_one()
        if self.allday:
            return self.start_date, 0.0
        local = pytz.utc.localize(self.start).astimezone(pytz.timezone(user.tz or self.env.user.tz or "UTC"))
        return local.date(), local.hour + local.minute / 60.0

    def action_field_visit(self):
        """Open my visit for this meeting, or a new one filled in from it. The meeting itself is not copied."""
        self.ensure_one()
        action = {
            "type": "ir.actions.act_window",
            "name": _("Field Visit"),
            "res_model": "field.visit",
            "view_mode": "form",
            "views": [(False, "form")],
        }
        visit = self.env["field.visit"].search(
            [("calendar_event_id", "=", self.id), ("user_id", "=", self.env.uid), ("state", "!=", "cancelled")], limit=1)
        if visit:
            return dict(action, res_id=visit.id)
        day, time = self._field_visit_schedule(self.env.user)
        lead = self.opportunity_id
        customer = lead.partner_id or self.partner_ids.filtered(lambda p: all(u.share for u in p.sudo().user_ids))[:1]
        return dict(action, context={
            "default_calendar_event_id": self.id,
            "default_lead_id": lead.id,
            "default_partner_id": customer.id,
            "default_visit_date": fields.Date.to_string(day),
            "default_visit_time": time,
        })

    def write(self, vals):
        result = super().write(vals)
        if {"start", "start_date", "allday"} & set(vals):
            # sudo: whoever moves the meeting may not be allowed to open the salesperson's visit.
            for visit in self.env["field.visit"].sudo().search(
                    [("calendar_event_id", "in", self.ids), ("state", "=", "planned")]):
                day, time = visit.calendar_event_id._field_visit_schedule(visit.user_id)
                if day and (visit.visit_date, visit.visit_time) != (day, time):
                    visit.write({"visit_date": day, "visit_time": time})
        return result
