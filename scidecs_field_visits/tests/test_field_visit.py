# -*- coding: utf-8 -*-
import base64
import io
from datetime import date, datetime, timedelta
from unittest.mock import patch

from PIL import Image

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, TransactionCase, new_test_user, tagged

from ..models.compat import ODOO_MAJOR
from ..models.field_visit import distance_m

HERE = {"latitude": 18.5204303, "longitude": 73.8567437, "accuracy": 12.4}


def photo_with_gps():
    image = Image.new("RGB", (40, 20), "red")
    exif = Image.Exif()
    exif[0x0112] = 6  # turned 90 degrees
    exif.get_ifd(0x8825)[1] = "N"
    exif.get_ifd(0x8825)[2] = (18.0, 31.0, 13.0)
    out = io.BytesIO()
    image.save(out, "JPEG", exif=exif)
    return base64.b64encode(out.getvalue()).decode()


@tagged("post_install", "-at_install")
class TestFieldVisit(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True, no_reset_password=True))
        cls.company = cls.env.company
        salesman = "base.group_user,sales_team.group_sale_salesman"
        cls.rep = new_test_user(cls.env, "fv_rep", groups=salesman)
        cls.colleague = new_test_user(cls.env, "fv_colleague", groups=salesman)
        cls.leader = new_test_user(cls.env, "fv_leader", groups=salesman)
        cls.boss = new_test_user(cls.env, "fv_boss", groups="base.group_user,sales_team.group_sale_manager")
        cls.employee = new_test_user(cls.env, "fv_employee", groups="base.group_user")
        cls.team = cls.env["crm.team"].create({
            "name": "West", "user_id": cls.leader.id, "company_id": False, "member_ids": [(6, 0, cls.rep.ids)]})
        cls.customer = cls.env["res.partner"].create({
            "name": "Shree Traders", "street": "1 MG Road", "city": "Pune", "phone": "+91 20 5555 0100",
            "partner_latitude": 18.5204303, "partner_longitude": 73.8567437})
        cls.outcome = cls.env.ref("scidecs_field_visits.outcome_positive")
        cls.Visit = cls.env["field.visit"]

    def visit(self, user=None, **values):
        user = user or self.rep
        return self.Visit.with_user(user).create({"partner_id": self.customer.id, **values})

    # ---------------------------------------------------------------- main flow
    def test_full_visit(self):
        visit = self.visit()
        self.assertEqual((visit.name, visit.state, visit.user_id, visit.team_id),
                         ("Shree Traders", "planned", self.rep, self.team))
        self.assertTrue(visit.can_check)
        visit.check_in(position=HERE)
        self.assertEqual((visit.state, visit.checkin_status, visit.checkin_distance, visit.checkin_accuracy),
                         ("in_progress", "near", 0, 13))
        self.assertIn("18.520430", visit.checkin_map_url)
        with self.assertRaisesRegex(UserError, "outcome"):
            visit.check_out(position=HERE)
        visit.write({"outcome_id": self.outcome.id, "note": "Wants a quote",
                     "followup_date": fields.Date.today() + timedelta(days=3), "followup_summary": "Send quote"})
        far = dict(HERE, latitude=18.60)
        visit.check_out(position=far)
        self.assertEqual((visit.state, visit.checkout_status, visit.location_flag), ("done", "far", True))
        self.assertAlmostEqual(visit.checkout_distance, 8848, delta=5)
        self.assertEqual(visit.done_rate, 100)
        activity = self.customer.activity_ids.filtered(lambda a: a.summary == "Send quote")
        self.assertEqual(activity.user_id, self.rep)
        self.assertFalse(visit.can_check)
        with self.assertRaises(UserError):
            visit.check_out(position=HERE)
        with self.assertRaises(UserError):
            visit.check_in(position=HERE)

    def test_followup_lands_on_the_lead(self):
        lead = self.env["crm.lead"].create({
            "name": "New shop", "partner_name": "Asha Stores", "type": "opportunity", "user_id": self.rep.id})
        visit = self.visit(partner_id=False, lead_id=lead.id, outcome_id=self.outcome.id,
                           followup_date=fields.Date.today())
        self.assertEqual(visit.name, "Asha Stores")
        visit.check_in(position=HERE)
        self.assertEqual(visit.checkin_status, "unknown")
        visit.check_out(position=HERE)
        self.assertIn(self.rep, lead.activity_ids.user_id)
        self.assertEqual(lead.with_user(self.rep).field_visit_count, 1)

    def test_no_location_needs_a_reason(self):
        visit = self.visit()
        for reason in (None, "", "   ", 5):
            with self.assertRaises(UserError):
                visit.check_in(reason=reason, gps_error="denied")
        self.assertEqual(visit.state, "planned")
        visit.check_in(reason="Basement, no signal", gps_error="timeout")
        self.assertEqual((visit.checkin_status, visit.checkin_gps_error, visit.checkin_reason, visit.location_flag),
                         ("none", "timeout", "Basement, no signal", True))
        self.assertFalse(visit.checkin_map_url)
        other = self.visit(self.colleague)
        other.check_in(reason="x", gps_error="<script>")
        self.assertFalse(other.checkin_gps_error)

    def test_bad_positions(self):
        visit = self.visit()
        for bad in ({"latitude": 91, "longitude": 0}, {"latitude": 1, "longitude": 181}, {"latitude": 1},
                    {"latitude": "x", "longitude": 1}, {"latitude": float("nan"), "longitude": 1},
                    {"latitude": 0, "longitude": 0}, dict(HERE, accuracy=-1), dict(HERE, accuracy=float("inf")),
                    [1, 2], "18.5,73.8"):
            with self.assertRaises(UserError, msg=str(bad)):
                visit.check_in(position=bad)
        self.assertEqual(visit.state, "planned")

    def test_accuracy_is_allowed_for(self):
        self.company.field_visit_radius = 500
        off = dict(HERE, latitude=18.5264303)  # about 667 m north
        visit = self.visit()
        visit.check_in(position=dict(off, accuracy=20))
        self.assertEqual(visit.checkin_status, "far")
        second = self.visit(self.colleague)
        second.check_in(position=dict(off, accuracy=300))
        self.assertEqual(second.checkin_status, "near")

    def test_one_visit_at_a_time(self):
        first, second = self.visit(), self.visit()
        self.assertEqual((first.sequence, second.sequence), (1, 2))
        first.check_in(position=HERE)
        with self.assertRaisesRegex(UserError, "Shree Traders"):
            second.check_in(position=HERE)

    def test_distance(self):
        self.assertAlmostEqual(distance_m(0, 0, 0, 1), 111195, delta=1)
        self.assertAlmostEqual(distance_m(0, 179.5, 0, -179.5), 111195, delta=1)
        self.assertEqual(distance_m(18, 73, 18, 73), 0)

    # ---------------------------------------------------------------- integrity
    def test_check_in_cannot_be_typed_in(self):
        visit = self.visit()
        for user in (self.rep, self.boss):
            for values in ({"state": "done"}, {"checkin_time": "2026-01-01 10:00:00"}, {"checkin_latitude": 1},
                           {"team_id": False}, {"location_erased": True}, {"checkin_status": "near"}):
                with self.assertRaises(AccessError):
                    visit.with_user(user).write(values)
            with self.assertRaises(AccessError):
                self.Visit.with_user(user).create({"partner_id": self.customer.id, "state": "done"})
        forged = self.Visit.with_user(self.rep).with_context(default_state="done", default_checkin_status="near").create(
            {"partner_id": self.customer.id})
        self.assertEqual((forged.state, forged.checkin_status), ("planned", False))
        visit.check_in(position=HERE)
        for values in ({"partner_id": self.env.company.partner_id.id}, {"visit_date": "2026-01-01"},
                       {"user_id": self.leader.id}):
            with self.assertRaises(UserError):
                visit.write(values)
        visit.write({"partner_id": self.customer.id, "visit_date": fields.Date.to_string(visit.visit_date), "note": "ok"})
        copy = visit.copy()
        self.assertEqual((copy.state, copy.checkin_time, copy.checkin_latitude), ("planned", False, 0))

    def test_only_the_salesperson_checks_in(self):
        visit = self.visit()
        for user in (self.leader, self.boss):
            self.assertFalse(visit.with_user(user).can_check)
            with self.assertRaisesRegex(UserError, "Only"):
                visit.with_user(user).check_in(position=HERE)
        with self.assertRaises(AccessError):
            visit.with_user(self.colleague).check_in(position=HERE)

    def test_cancel_and_delete(self):
        visit = self.visit()
        visit.action_cancel()
        with self.assertRaises(UserError):
            visit.check_in(position=HERE)
        visit.action_plan_again()
        visit.check_in(position=HERE)
        with self.assertRaises(UserError):
            visit.action_cancel()
        with self.assertRaises(UserError):
            visit.unlink()
        visit.with_user(self.boss).unlink()
        self.visit().unlink()

    def test_customer_or_lead_is_needed(self):
        with self.assertRaises(ValidationError):
            self.Visit.with_user(self.rep).create({"visit_date": "2026-01-05"})
        with self.assertRaises(ValidationError):
            self.visit(visit_time=25)

    # ---------------------------------------------------------------- who sees what
    def test_visibility(self):
        mine, theirs = self.visit(), self.visit(self.colleague)
        both = mine | theirs

        def seen(user):
            return self.Visit.with_user(user).search([("id", "in", both.ids)])
        self.assertEqual(seen(self.rep), mine)
        self.assertEqual(seen(self.colleague), theirs)
        self.assertEqual(seen(self.leader), mine, "A leader sees the team, not everybody")
        self.assertEqual(seen(self.boss), both)
        with self.assertRaises(AccessError):
            seen(self.employee)
        with self.assertRaises(AccessError):
            theirs.with_user(self.rep).read(["checkin_latitude"])
        all_documents = new_test_user(self.env, "fv_all", groups="base.group_user,sales_team.group_sale_salesman_all_leads")
        self.assertFalse(seen(all_documents), "All Documents is about leads, not about colleagues' locations")

    def test_assigning(self):
        planned = self.visit(self.leader, user_id=self.rep.id)
        self.assertEqual(planned.team_id, self.team)
        with self.assertRaises(AccessError):
            self.visit(self.rep, user_id=self.colleague.id)
        with self.assertRaises(AccessError):
            self.visit(self.rep).write({"user_id": self.colleague.id})

    def test_lead_the_salesperson_cannot_open(self):
        lead = self.env["crm.lead"].create({
            "name": "Secret", "partner_name": "Asha Stores", "city": "Nashik", "user_id": self.boss.id})
        visit = self.visit(self.boss, partner_id=False, lead_id=lead.id, user_id=self.rep.id).with_user(self.rep)
        visit.invalidate_recordset()
        self.assertFalse(visit.address)
        data = visit.web_read({"name": {}, "address": {}, "lead_id": {"fields": {"display_name": {}}}})
        self.assertEqual(data[0]["name"], "Asha Stores")
        visit.write({"outcome_id": self.outcome.id, "followup_date": "2026-12-30"})
        visit.check_in(position=HERE)
        visit.check_out(position=HERE)
        self.assertTrue(visit.activity_ids, "The follow-up stays on the visit")

    def test_multi_company(self):
        other = self.env["res.company"].create({"name": "Second"})
        self.boss.write({"company_ids": [(4, other.id)]})
        visit = self.visit(self.boss, company_id=other.id)
        Visits = self.Visit.with_user(self.boss)
        self.assertFalse(Visits.with_context(allowed_company_ids=self.company.ids).search([("id", "=", visit.id)]))
        self.assertTrue(Visits.with_context(allowed_company_ids=other.ids).search([("id", "=", visit.id)]))
        self.customer.company_id = self.company
        with self.assertRaises(UserError):
            self.visit(self.boss, company_id=other.id)

    # ---------------------------------------------------------------- customer position
    def test_set_customer_position(self):
        self.customer.write({"partner_latitude": 0, "partner_longitude": 0})
        visit, earlier = self.visit(), self.visit(self.colleague)
        visit.check_in(position=HERE)
        earlier.check_in(position=dict(HERE, latitude=19))
        self.assertEqual(visit.checkin_status, "unknown")
        self.assertFalse(visit.can_set_position)
        with self.assertRaises(AccessError):
            visit.action_set_customer_position()
        self.assertTrue(visit.with_user(self.boss).can_set_position)
        visit.with_user(self.boss).action_set_customer_position()
        self.assertAlmostEqual(self.customer.partner_latitude, HERE["latitude"], places=5)
        self.assertEqual((visit.checkin_status, earlier.checkin_status), ("near", "far"))

    # ---------------------------------------------------------------- privacy
    def test_locations_are_erased(self):
        self.company.field_visit_retention_days = 30
        old, recent = self.visit(outcome_id=self.outcome.id), self.visit(outcome_id=self.outcome.id)
        with patch.object(fields.Datetime, "now", return_value=datetime.now().replace(microsecond=0) - timedelta(days=31)):
            old.check_in(position=HERE)
            old.check_out(position=HERE)
        recent.check_in(position=HERE)
        self.assertGreaterEqual(self.Visit._cron_erase_locations(), 1)
        self.assertEqual((old.checkin_latitude, old.checkout_longitude, old.checkin_accuracy, old.location_erased),
                         (0, 0, 0, True))
        self.assertTrue(old.checkin_time)
        self.assertEqual(old.checkin_status, "near")
        self.assertFalse(old.checkin_map_url)
        self.assertFalse(old.with_user(self.boss).can_set_position)
        self.assertTrue(recent.checkin_latitude)
        recent.sudo().write({"checkin_time": datetime(2020, 1, 1)})
        self.company.field_visit_retention_days = 0
        self.Visit._cron_erase_locations()
        self.assertTrue(recent.checkin_latitude)
        with self.assertRaises(ValidationError):
            self.company.field_visit_retention_days = -1

    def test_photo_loses_its_gps_data(self):
        source = photo_with_gps()
        self.assertTrue(Image.open(io.BytesIO(base64.b64decode(source))).getexif())
        visit = self.visit()
        visit.photo = source
        visit.flush_recordset()
        visit.invalidate_recordset()
        stored = visit.photo
        raw = stored.content if hasattr(stored, "content") else base64.b64decode(stored)
        image = Image.open(io.BytesIO(raw))
        self.assertFalse(image.getexif())
        self.assertEqual(image.size, (20, 40), "Turned upright before the data is dropped")
        with self.assertRaises(UserError):
            visit.photo = base64.b64encode(b"not a photo").decode()
        if ODOO_MAJOR >= 20:  # what the Odoo 20 web client sends
            visit.write({"photo": {"filename": "shop.jpg", "content": source}})
            self.assertFalse(Image.open(io.BytesIO(visit.photo.content)).getexif())

    def test_map_links(self):
        visit = self.visit()
        self.assertTrue(visit.directions_url.startswith("https://www.google.com/maps/search/"))
        self.company.field_visit_map = "osm"
        visit.invalidate_recordset()
        self.assertTrue(visit.directions_url.startswith("https://www.openstreetmap.org/"))
        self.customer.write({"partner_latitude": 0, "partner_longitude": 0, "street": "1 & 2 MG Road"})
        self.assertIn("1+%26+2+MG+Road", visit.directions_url)

    # ---------------------------------------------------------------- meetings and screens
    def test_meeting(self):
        self.rep.tz = "Asia/Kolkata"
        meeting = self.env["calendar.event"].with_user(self.rep).create({
            "name": "Demo", "start": "2026-12-28 05:30:00", "stop": "2026-12-28 06:30:00",
            "partner_ids": [(6, 0, (self.rep.partner_id | self.customer).ids)]})
        count = self.env["calendar.event"].search_count([])
        action = meeting.action_field_visit()
        visit = self.Visit.with_user(self.rep).with_context(**action["context"]).create({})
        self.assertEqual((visit.visit_date, visit.visit_time, visit.partner_id, visit.calendar_event_id),
                         (date(2026, 12, 28), 11.0, self.customer, meeting))
        self.assertEqual(self.env["calendar.event"].search_count([]), count, "No second meeting")
        self.assertEqual(meeting.action_field_visit()["res_id"], visit.id)
        meeting.write({"start": "2026-12-29 20:00:00", "stop": "2026-12-29 21:00:00"})
        self.assertEqual((visit.visit_date, visit.visit_time), (date(2026, 12, 30), 1.5))
        meeting.unlink()
        self.assertTrue(visit.exists())

    def test_screens(self):
        self.assertFalse(self.Visit.with_user(self.rep).search([]), "Empty database")
        self.visit()
        lead = self.env["crm.lead"].create({"name": "L", "partner_id": self.customer.id, "user_id": self.rep.id})
        with Form(self.Visit.with_user(self.rep)) as form:
            form.lead_id = lead
            self.assertEqual(form.partner_id, self.customer)
        for view in ("list" if ODOO_MAJOR >= 18 else "tree", "form", "kanban", "calendar", "pivot", "graph", "search"):
            self.Visit.with_user(self.rep).get_view(view_type=view)
        self.assertEqual(self.customer.with_user(self.rep).action_field_visits()["domain"], [("partner_id", "=", self.customer.id)])
        self.env["res.partner"].with_user(self.employee).get_view(view_type="form")
        self.customer.with_user(self.employee).read(["name"])
        settings = self.env["res.config.settings"].create({"field_visit_radius": 250})
        settings.execute()
        self.assertEqual(self.company.field_visit_radius, 250)

    def test_scheduled_jobs_do_not_stop(self):
        for name in ("cron_erase_locations", "cron_scidecs_usage"):
            cron = self.env.ref("scidecs_field_visits." + name)
            self.assertTrue(cron.active)
            if "numbercall" in cron._fields:  # Odoo 17
                self.assertEqual(cron.numbercall, -1)

    def test_usage_counts_only(self):
        self.visit().check_in(position=HERE)
        stats = self.env["field.visit.usage"]._stats()
        self.assertEqual((stats["visits"], stats["checkins_with_location"], stats["salespeople"]), (1, 1, 1))
        self.assertTrue(all(isinstance(value, int) for value in stats.values()))
