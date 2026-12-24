# -*- coding: utf-8 -*-
{
    "name": "Field Visits with GPS",
    "summary": "Plan customer visits and check in from the phone",
    "description": """
Field Visits with GPS
=====================
Plan customer visits and check in from the phone. Free, for Odoo 18, 19 and 20, Community and Enterprise.
""",
    "version": "19.0.1.0.0",
    "category": "Sales/CRM",
    "author": "Scidecs",
    "maintainer": "Scidecs",
    "website": "https://www.scidecs.com/contact?source=odoo-store-field-visits",
    "support": "hello@scidecs.com",
    "license": "LGPL-3",
    "depends": ["crm", "mail", "web"],
    "data": [
        "security/ir.model.access.csv",
        "security/ir_rule_data.xml",
        "views/menus.xml",
        "data/scidecs_usage_data.xml",
    ],
    "images": ["static/description/cover.png"],
    "application": True,
    "installable": True,
    "auto_install": False,
}
