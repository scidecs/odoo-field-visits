# -*- coding: utf-8 -*-
import base64
import binascii
import io
import math
from datetime import timedelta
from urllib.parse import quote_plus

from PIL import Image, ImageOps

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from .compat import aggregate, can_access, ensure_access

EARTH_RADIUS_M = 6371008.8
PHOTO_MAX_PIXELS = 50e6

LOCATION_STATUS = [
    ("near", "Near"),
    ("far", "Far"),
    ("unknown", "No customer position"),
    ("none", "No location"),
]
GPS_ERRORS = [
    ("denied", "Location permission refused"),
    ("unavailable", "Position not available"),
    ("timeout", "Position took too long"),
    ("insecure", "Page not opened over HTTPS"),
    ("unsupported", "Browser has no location support"),
]
# Written only by check-in, check-out, cancel, reset and the clean-up job. Everybody else, including
# administrators and direct API calls, gets an error, so a check-in can't be typed in afterwards.
PROTECTED = {
    "state", "team_id", "duration", "location_flag", "done_rate", "location_erased",
    *("%s_%s" % (step, name) for step in ("checkin", "checkout") for name in (
        "time", "latitude", "longitude", "accuracy", "distance", "status", "gps_error", "reason")),
}
# What was visited, by whom and when can't change once the visit has started.
LOCKED_AFTER_START = {"partner_id", "user_id", "visit_date", "company_id"}


def distance_m(lat1, lon1, lat2, lon2):
    """Straight-line distance in metres (haversine)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(min(1.0, a)))


class FieldVisit(models.Model):
    _name = "field.visit"
    _description = "Field Visit"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "visit_date desc, sequence, id"
    _check_company_auto = True

    name = fields.Char(string="Visit", compute="_compute_name", store=True)
    company_id = fields.Many2one("res.company", required=True, index=True, default=lambda self: self.env.company)
    user_id = fields.Many2one(
        "res.users", string="Salesperson", required=True, index=True, tracking=True,
        default=lambda self: self.env.user, domain="[('share', '=', False)]")
    team_id = fields.Many2one(
        "crm.team", string="Sales Team", compute="_compute_team_id", store=True, index=True,
        help="Main sales team of the salesperson when the visit was assigned. Its team leader can see the visit.")
    partner_id = fields.Many2one("res.partner", string="Customer", index=True, tracking=True, check_company=True)
    lead_id = fields.Many2one(
        "crm.lead", string="Lead / Opportunity", index="btree_not_null", tracking=True, check_company=True)
    calendar_event_id = fields.Many2one(
        "calendar.event", string="Meeting", index="btree_not_null", ondelete="set null", copy=False,
        help="The meeting this visit was planned from. Moving the meeting moves the planned visit.")
    purpose_id = fields.Many2one("field.visit.purpose", string="Purpose", tracking=True)
    visit_date = fields.Date(
        string="Date", required=True, index=True, tracking=True, default=fields.Date.context_today)
    visit_time = fields.Float(string="Planned Time", **aggregate(None), help="Optional. Leave at 00:00 for any time.")
    sequence = fields.Integer(
        string="Stop", copy=False, **aggregate(None), default=0,
        help="Order of the visits on the day. Drag the visits in My Day to change it.")
    plan_note = fields.Text(string="To Prepare")

    state = fields.Selection(
        [("planned", "Planned"), ("in_progress", "Checked In"), ("done", "Done"), ("cancelled", "Cancelled")],
        string="Status", required=True, default="planned", copy=False, index=True, tracking=True, readonly=True)

    checkin_time = fields.Datetime(string="Checked In", copy=False, readonly=True)
    checkin_latitude = fields.Float(digits=(10, 7), copy=False, readonly=True, **aggregate(None))
    checkin_longitude = fields.Float(digits=(10, 7), copy=False, readonly=True, **aggregate(None))
    checkin_accuracy = fields.Integer(
        string="Accuracy (m)", copy=False, readonly=True, **aggregate(None), help="As reported by the phone.")
    checkin_distance = fields.Integer(
        string="Distance (m)", copy=False, readonly=True, **aggregate("avg"),
        help="Straight line between the check-in and the customer's position.")
    checkin_status = fields.Selection(LOCATION_STATUS, string="Check-in Location", copy=False, readonly=True)
    checkin_gps_error = fields.Selection(GPS_ERRORS, string="Why No Location", copy=False, readonly=True)
    checkin_reason = fields.Char(string="Reason Given", copy=False, readonly=True)
    checkin_map_url = fields.Char(string="Check-in Map", compute="_compute_map_urls")

    checkout_time = fields.Datetime(string="Checked Out", copy=False, readonly=True)
    checkout_latitude = fields.Float(digits=(10, 7), copy=False, readonly=True, **aggregate(None))
    checkout_longitude = fields.Float(digits=(10, 7), copy=False, readonly=True, **aggregate(None))
    checkout_accuracy = fields.Integer(string="Accuracy at Check-out (m)", copy=False, readonly=True, **aggregate(None))
    checkout_distance = fields.Integer(string="Distance at Check-out (m)", copy=False, readonly=True, **aggregate("avg"))
    checkout_status = fields.Selection(LOCATION_STATUS, string="Check-out Location", copy=False, readonly=True)
    checkout_gps_error = fields.Selection(GPS_ERRORS, string="Why No Location at Check-out", copy=False, readonly=True)
    checkout_reason = fields.Char(string="Reason Given at Check-out", copy=False, readonly=True)
    checkout_map_url = fields.Char(string="Check-out Map", compute="_compute_map_urls")

    location_erased = fields.Boolean(string="Location Erased", copy=False, readonly=True)
    location_flag = fields.Boolean(
        string="Location to Check", compute="_compute_location_flag", store=True,
        help="Checked in or out without a location, or far from the customer.")
    duration = fields.Float(string="Time on Site (hours)", compute="_compute_duration", store=True, **aggregate("avg"))
    done_rate = fields.Float(string="Done (%)", compute="_compute_done_rate", store=True, **aggregate("avg"))

    outcome_id = fields.Many2one("field.visit.outcome", string="Outcome", copy=False, tracking=True)
    note = fields.Text(string="Notes", copy=False)
    photo = fields.Image(max_width=1600, max_height=1600, copy=False)
    followup_date = fields.Date(string="Follow Up On", copy=False)
    followup_type_id = fields.Many2one(
        "mail.activity.type", string="Follow-up Type", copy=False, domain="[('res_model', '=', False)]")
    followup_summary = fields.Char(string="What to Do", copy=False)

    address = fields.Char(compute="_compute_address")
    phone = fields.Char(compute="_compute_address")
    directions_url = fields.Char(string="Directions", compute="_compute_address")
    retention_days = fields.Integer(related="company_id.field_visit_retention_days", string="Locations Kept (days)")
    can_check = fields.Boolean(compute="_compute_rights")
    can_set_position = fields.Boolean(compute="_compute_rights")

    # ------------------------------------------------------------------ computes
    @api.depends("partner_id.complete_name", "lead_id.name", "lead_id.partner_name")
    def _compute_name(self):
        for visit in self:
            visit.name = visit.partner_id.complete_name or visit.lead_id.partner_name or visit.lead_id.name or False

    @api.depends("user_id")
    def _compute_team_id(self):
        for visit in self:
            visit.team_id = visit.user_id.sale_team_id

    @api.depends("checkin_status", "checkout_status")
    def _compute_location_flag(self):
        for visit in self:
            visit.location_flag = bool({visit.checkin_status, visit.checkout_status} & {"far", "none"})

    @api.depends("checkin_time", "checkout_time")
    def _compute_duration(self):
        for visit in self:
            start, stop = visit.checkin_time, visit.checkout_time
            visit.duration = (stop - start).total_seconds() / 3600 if start and stop else 0.0

    @api.depends("state")
    def _compute_done_rate(self):
        for visit in self:
            visit.done_rate = 100.0 if visit.state == "done" else 0.0

    @api.depends("company_id.field_visit_map", "partner_id.partner_latitude", "partner_id.partner_longitude",
                 *("%s.%s" % (source, name) for source in ("partner_id", "lead_id")
                   for name in ("phone", "street", "street2", "city", "state_id", "zip", "country_id")))
    def _compute_address(self):
        for visit in self:
            # A team leader may plan a visit for a lead the salesperson can't open: show what is allowed, don't fail.
            lead = visit.lead_id if visit.lead_id and can_access(visit.lead_id, "read") else self.env["crm.lead"]
            source = visit.partner_id or lead
            parts = [source.street, source.street2, source.city, source.state_id.name, source.zip,
                     source.country_id.name] if source else []
            visit.address = ", ".join(part.strip() for part in parts if part and part.strip()) or False
            visit.phone = visit.partner_id.phone or lead.phone or False
            lat, lon = visit.partner_id.partner_latitude, visit.partner_id.partner_longitude
            if lat or lon:
                visit.directions_url = visit._map_url(lat, lon)
            elif visit.address and source.city:
                visit.directions_url = visit._map_url(query=visit.address)
            else:
                visit.directions_url = False

    @api.depends("checkin_latitude", "checkin_longitude", "checkin_status",
                 "checkout_latitude", "checkout_longitude", "checkout_status", "location_erased")
    def _compute_map_urls(self):
        for visit in self:
            for step in ("checkin", "checkout"):
                visit["%s_map_url" % step] = visit._has_position(step) and visit._map_url(
                    visit["%s_latitude" % step], visit["%s_longitude" % step])

    @api.depends("user_id", "state", "team_id", "partner_id", "checkin_status", "location_erased")
    @api.depends_context("uid")
    def _compute_rights(self):
        user = self.env.user
        for visit in self:
            visit.can_check = visit.user_id == user and visit.state in ("planned", "in_progress")
            visit.can_set_position = bool(
                visit.partner_id and visit._has_position("checkin") and visit._is_supervised_by(user))

    def _has_position(self, step):
        self.ensure_one()
        return self["%s_status" % step] in ("near", "far", "unknown") and not self.location_erased and bool(
            self["%s_latitude" % step] or self["%s_longitude" % step])

    def _is_supervised_by(self, user):
        self.ensure_one()
        return user.has_group("sales_team.group_sale_manager") or self.sudo().team_id.user_id == user

    def _map_url(self, lat=None, lon=None, query=None):
        osm = (self.company_id or self.env.company).sudo().field_visit_map == "osm"
        if query is None:
            point = "%.6f,%.6f" % (lat, lon)
            if osm:
                return "https://www.openstreetmap.org/?mlat=%.6f&mlon=%.6f#map=17/%.6f/%.6f" % (lat, lon, lat, lon)
            return "https://www.google.com/maps/search/?api=1&query=" + quote_plus(point)
        if osm:
            return "https://www.openstreetmap.org/search?query=" + quote_plus(query)
        return "https://www.google.com/maps/search/?api=1&query=" + quote_plus(query)

    # ------------------------------------------------------------------ rules
    # user_id and visit_date always have a value, so this also runs when neither customer nor lead was sent.
    @api.constrains("partner_id", "lead_id", "user_id", "visit_date")
    def _check_customer(self):
        for visit in self:
            if not visit.partner_id and not visit.lead_id:
                raise ValidationError(self.env._("Choose the customer or the lead to visit."))

    @api.constrains("visit_time")
    def _check_visit_time(self):
        for visit in self:
            if not 0 <= visit.visit_time < 24:
                raise ValidationError(self.env._("The planned time must be between 00:00 and 23:59."))

    @api.onchange("lead_id")
    def _onchange_lead_id(self):
        if self.lead_id.partner_id and not self.partner_id:
            self.partner_id = self.lead_id.partner_id

    @api.model
    def _refuse_protected(self, names):
        if not self.env.su and PROTECTED & set(names):
            raise AccessError(self.env._(
                "Status, times and locations are recorded by the Check in and Check out buttons and can't be edited."))

    @api.model_create_multi
    def create(self, vals_list):
        forged = {"default_%s" % name for name in PROTECTED} & set(self.env.context)
        if forged:  # e.g. a kanban column or a crafted request
            self = self.with_context({k: v for k, v in self.env.context.items() if k not in forged})
        last = {}
        cleaned = []
        for vals in vals_list:
            self._refuse_protected(vals)
            vals = dict(vals)
            if vals.get("photo"):
                vals["photo"] = self._clean_photo(vals["photo"])
            if not vals.get("sequence"):  # last stop of that person's day
                user = vals.get("user_id") or self.env.context.get("default_user_id") or self.env.uid
                day = fields.Date.to_date(
                    vals.get("visit_date") or self.env.context.get("default_visit_date")
                    or fields.Date.context_today(self))
                if (user, day) not in last:
                    last[user, day] = self.search(
                        [("user_id", "=", user), ("visit_date", "=", day)], order="sequence desc", limit=1).sequence
                last[user, day] += 1
                vals["sequence"] = last[user, day]
            cleaned.append(vals)
        return super().create(cleaned)

    def write(self, vals):
        self._refuse_protected(vals)
        if not self.env.su:
            for visit in self.filtered(lambda v: v.state != "planned"):
                locked = LOCKED_AFTER_START | (set() if visit.partner_id else {"lead_id"})
                if any(visit._differs(name, vals[name]) for name in locked & set(vals)):
                    raise UserError(self.env._(
                        "The customer, salesperson and date of %s can't change after check-in. Plan a new visit instead.",
                        visit.name))
        if vals.get("photo"):
            vals = dict(vals, photo=self._clean_photo(vals["photo"]))
        result = super().write(vals)
        if "user_id" in vals:
            # Without this, a visit could be pushed to someone outside the writer's team.
            ensure_access(self, "write")
        return result

    def _differs(self, name, value):
        if name == "visit_date":
            return self.visit_date != fields.Date.to_date(value)
        return self[name].id != (value or False)

    @api.ondelete(at_uninstall=False)
    def _unlink_only_planned(self):
        if self.env.su or self.env.user.has_group("sales_team.group_sale_manager"):
            return
        if any(visit.checkin_time for visit in self):
            raise UserError(self.env._("Only a sales administrator can delete a visit after check-in."))

    @api.model
    def _clean_photo(self, value):
        """Re-encode the photo without its metadata: phones store GPS coordinates inside the file."""
        if isinstance(value, dict):  # Odoo 20 sends {"filename": ..., "content": ...}
            if not value.get("content"):
                return value  # only the file name changed
            value = value["content"]
        try:
            raw = value.content if hasattr(value, "content") else base64.b64decode(value)
            image = Image.open(io.BytesIO(raw))
            if image.width * image.height > PHOTO_MAX_PIXELS:
                raise ValueError("too large")
            image = ImageOps.exif_transpose(image).convert("RGB")
            image.thumbnail((1600, 1600))
            clean = Image.new("RGB", image.size)
            clean.paste(image)
            out = io.BytesIO()
            clean.save(out, "JPEG", quality=85)
        except (OSError, ValueError, TypeError, SyntaxError, binascii.Error, Image.DecompressionBombError) as err:
            raise UserError(self.env._("This photo can't be read. Use a JPG or PNG photo under 50 megapixels.")) from err
        return base64.b64encode(out.getvalue()).decode()

    # ------------------------------------------------------------------ check-in and check-out
    @api.model
    def _read_position(self, position):
        """Validate the browser's position; returns (lat, lon, accuracy)."""
        try:
            lat, lon = float(position["latitude"]), float(position["longitude"])
            accuracy = float(position.get("accuracy") or 0)
            valid = (-90 <= lat <= 90 and -180 <= lon <= 180 and math.isfinite(accuracy) and accuracy >= 0
                     and (lat or lon))
        except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
            valid = False
        if not valid:
            raise UserError(self.env._("The phone sent a position that can't be right. Try again."))
        return lat, lon, min(int(math.ceil(accuracy)), 10_000_000)

    def _compare_with_customer(self, lat, lon, accuracy):
        """(status, distance in metres) for a position taken for this visit."""
        self.ensure_one()
        partner = self.partner_id.sudo()
        if not (partner.partner_latitude or partner.partner_longitude):
            return "unknown", 0
        distance = int(round(distance_m(lat, lon, partner.partner_latitude, partner.partner_longitude)))
        near = distance - accuracy <= self.company_id.sudo().field_visit_radius
        return ("near" if near else "far"), distance

    def _step_values(self, step, position, reason, gps_error):
        self.ensure_one()
        values = {"time": fields.Datetime.now(), "location_erased": False}
        if position:
            lat, lon, accuracy = self._read_position(position)
            status, distance = self._compare_with_customer(lat, lon, accuracy)
            values.update(latitude=lat, longitude=lon, accuracy=accuracy, distance=distance, status=status)
        else:
            reason = reason.strip()[:250] if isinstance(reason, str) else ""
            if not reason:
                raise UserError(self.env._("Say why there is no location. Your manager sees the reason."))
            values.update(status="none", reason=reason,
                          gps_error=gps_error if gps_error in dict(GPS_ERRORS) else False)
        erased = values.pop("location_erased")
        return {"location_erased": erased, **{"%s_%s" % (step, key): value for key, value in values.items()}}

    def _check_is_mine(self):
        self.ensure_one()
        ensure_access(self, "write")
        if self.user_id != self.env.user:
            raise UserError(self.env._("Only %s can check in and out of this visit.", self.user_id.sudo().name))

    def check_in(self, position=None, reason=None, gps_error=None):
        """Called by the Check in button. ``position`` comes from the browser; without one a reason is required."""
        self._check_is_mine()
        if self.state != "planned":
            raise UserError(self.env._("This visit is not waiting for a check-in. Reload the page."))
        # sudo: the count must not depend on which companies are switched on.
        other = self.sudo().search([("user_id", "=", self.env.uid), ("state", "=", "in_progress")], limit=1)
        if other:
            raise UserError(self.env._("You are still checked in at %s. Check out there first.", other.name))
        # sudo: these fields are closed to normal writes; the checks above decide who gets here.
        self.sudo().write(dict(self._step_values("checkin", position, reason, gps_error), state="in_progress"))
        return True

    def check_out(self, position=None, reason=None, gps_error=None):
        """Called by the Check out button."""
        self._check_is_mine()
        if self.state != "in_progress":
            raise UserError(self.env._("Check in to this visit first."))
        if not self.outcome_id:
            raise UserError(self.env._("Choose the outcome of the visit before you check out."))
        self.sudo().write(dict(self._step_values("checkout", position, reason, gps_error), state="done"))
        self._create_followup()
        return True

    def _create_followup(self):
        """Put the next step where the salesperson works: on the lead, else the customer, else the visit."""
        self.ensure_one()
        if not self.followup_date:
            return self.env["mail.activity"]
        target = next(record for record in (self.lead_id, self.partner_id, self)
                      if record and can_access(record, "write"))
        activity_type = self.followup_type_id or self.env.ref("mail.mail_activity_data_todo", raise_if_not_found=False)
        return target.activity_schedule(
            activity_type_id=activity_type.id if activity_type else False,
            date_deadline=self.followup_date,
            summary=self.followup_summary or self.env._("Follow up on the visit of %s", self.visit_date),
            user_id=self.user_id.id)

    def action_cancel(self):
        ensure_access(self, "write")
        if any(visit.state != "planned" for visit in self):
            raise UserError(self.env._("Only a planned visit can be cancelled."))
        self.sudo().write({"state": "cancelled"})
        return True

    def action_plan_again(self):
        ensure_access(self, "write")
        if any(visit.state != "cancelled" for visit in self):
            raise UserError(self.env._("Only a cancelled visit can be planned again."))
        self.sudo().write({"state": "planned"})
        return True

    def action_set_customer_position(self):
        """Use this check-in as the customer's position, so later check-ins have a distance."""
        self.ensure_one()
        ensure_access(self, "write")
        if not self._is_supervised_by(self.env.user):
            raise AccessError(self.env._("Only the team leader or a sales administrator can set the customer's position."))
        if not self.partner_id or not self._has_position("checkin"):
            raise UserError(self.env._("This visit has no customer or no check-in location."))
        self.partner_id.write({"partner_latitude": self.checkin_latitude, "partner_longitude": self.checkin_longitude})
        visits = self | self.search([
            ("partner_id", "=", self.partner_id.id), ("checkin_status", "=", "unknown"), ("location_erased", "=", False)])
        for visit in visits:
            values = {}
            for step in ("checkin", "checkout"):
                if visit._has_position(step):
                    values["%s_status" % step], values["%s_distance" % step] = visit._compare_with_customer(
                        visit["%s_latitude" % step], visit["%s_longitude" % step], visit["%s_accuracy" % step])
            visit.sudo().write(values)
        return True

    # ------------------------------------------------------------------ privacy
    @api.model
    def _cron_erase_locations(self):
        """Erase coordinates, accuracy and distance after each company's retention period."""
        blank = {"%s_%s" % (step, name): 0 for step in ("checkin", "checkout")
                 for name in ("latitude", "longitude", "accuracy", "distance")}
        now = fields.Datetime.now()
        total = 0
        for company in self.env["res.company"].sudo().search([("field_visit_retention_days", ">", 0)]):
            limit = now - timedelta(days=company.field_visit_retention_days)
            visits = self.sudo().with_context(tracking_disable=True, active_test=False).search([
                ("company_id", "=", company.id), ("location_erased", "=", False),
                ("checkin_time", "<", limit), "|", ("checkout_time", "=", False), ("checkout_time", "<", limit)])
            visits.write(dict(blank, location_erased=True))
            total += len(visits)
        return total
