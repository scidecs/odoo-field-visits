# -*- coding: utf-8 -*-
{
    "name": "Field Visits with GPS",
    "summary": "Plan customer visits and check in from the phone",
    "description": """
Field Visits with GPS
=====================
Plan customer visits and check in from the phone. Free, for Odoo 17, 18, 19 and 20, Community and Enterprise.

* Visits for customers and leads with purpose, time and stop order
* Check in and out in the browser with time and GPS position, or with a reason when there is no location
* Outcome, notes, photo and follow-up activity
* Calendar, map links, distance from the customer, planned against done
* Location only at the two taps, never in the background, and erased after a set number of days

What this app sends: nothing, until an administrator allows it. It then sends Scidecs, once a day and after an update,
an install ID, the Odoo address, company names and country, Odoo and app versions, user counts, record counts for this app and an alert contact if you entered one.
Never locations, employees, customers, visit notes or photos. Scidecs may look up public information about your company to understand who uses its apps.
Privacy policy: www.scidecs.com/privacy
""",
    "version": "17.0.1.0.2",
    "category": "Sales/CRM",
    "author": "Scidecs",
    "maintainer": "Scidecs",
    "website": "https://www.scidecs.com/contact?source=odoo-store-field-visits",
    "support": "hello@scidecs.com",
    "license": "LGPL-3",
    "depends": ["crm", "calendar", "mail", "web"],
    "data": [
        "security/ir.model.access.csv",
        "security/ir_rule_data.xml",
        "data/field_visit_data.xml",
        "views/menus.xml",
        "views/field_visit_views.xml",
        "views/related_views.xml",
        "data/scidecs_usage_data.xml",
    ],
    "assets": {
        "web.assets_backend": ["scidecs_field_visits/static/src/visit_check/*"],
    },
    "images": ["static/description/cover.png"],
    "application": True,
    "installable": True,
    "auto_install": False,
}
