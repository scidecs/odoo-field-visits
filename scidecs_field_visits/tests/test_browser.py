# -*- coding: utf-8 -*-
"""The check-in button in a real browser, with a stand-in for the phone's position."""
from odoo.tests import HttpCase, new_test_user, tagged

from ..models.compat import ODOO_MAJOR

FLOW = """
(async () => {
    const until = async (what, find) => {
        for (let i = 0; i < 200; i++) {
            const found = find();
            if (found) { return found; }
            await new Promise((resolve) => setTimeout(resolve, 100));
        }
        throw new Error("Not found: " + what + " in: " + document.body.innerText.slice(0, 600));
    };
    const $ = (selector) => document.querySelector(selector);
    let answer = (ok, refuse) => refuse({ code: 1 });
    let asked = 0;
    Object.defineProperty(navigator, "geolocation", { configurable: true, value: {
        getCurrentPosition: (ok, refuse) => { asked++; answer(ok, refuse); },
        watchPosition: () => { throw new Error("The app must never follow a position"); },
    }});
    const card = await until("card", () => [...document.querySelectorAll(".o_kanban_record")].find(
        (el) => el.innerText.includes("Browser Test Shop")));
    if (asked) { throw new Error("Position asked before a tap"); }
    card.querySelector(".fw-bold").click();
    (await until("check in", () => $(".o_field_visit_button"))).click();
    const reason = await until("reason", () => $(".o_field_visit_check .alert input"));
    reason.value = "Permission refused";
    reason.dispatchEvent(new Event("input", { bubbles: true }));
    $(".o_field_visit_check .alert button").click();
    await until("check out", () => $(".o_field_visit_button.btn-success"));
    answer = (ok) => ok({ coords: { latitude: 18.52, longitude: 73.85, accuracy: 9.5 } });
    $(".o_field_visit_button").click();
    await until("done", () => !$(".o_field_visit_button"));
    if (asked !== 2) { throw new Error("Position asked " + asked + " times"); }
    console.log("test successful");
})().catch((error) => console.error(String(error)));
"""


@tagged("post_install", "-at_install")
class TestBrowser(HttpCase):

    def test_check_in_and_out(self):
        rep = new_test_user(self.env, "fv_browser", groups="base.group_user,sales_team.group_sale_salesman", tz="UTC")
        shop = self.env["res.partner"].create({"name": "Browser Test Shop"})
        visit = self.env["field.visit"].with_user(rep).create({
            "partner_id": shop.id, "outcome_id": self.env.ref("scidecs_field_visits.outcome_positive").id})
        action = self.env.ref("scidecs_field_visits.action_my_day")
        url = "/odoo/action-%s" if ODOO_MAJOR >= 18 else "/web#action=%s"
        self.browser_js(url % action.id, FLOW, login="fv_browser")
        visit.invalidate_recordset()
        self.assertEqual((visit.state, visit.checkin_status, visit.checkin_gps_error, visit.checkin_reason),
                         ("done", "none", "denied", "Permission refused"))
        self.assertEqual((visit.checkout_status, visit.checkout_accuracy), ("unknown", 10))
