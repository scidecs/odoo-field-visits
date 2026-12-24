# -*- coding: utf-8 -*-
"""Small shims so one code base installs on Odoo 17, 18, 19 and 20."""
from odoo import models, release
from odoo.exceptions import AccessError

ODOO_MAJOR = int(str(release.version_info[0]).split("~")[-1].split(".")[0])

# Odoo 19+ ignores ``_sql_constraints``; ``models.Constraint`` does not exist on
# Odoo 18. Both forms yield the same PostgreSQL constraint name.
HAS_CONSTRAINT = hasattr(models, "Constraint")

# ``type='json'`` is a deprecated alias of ``jsonrpc`` since Odoo 19.
JSON_ROUTE = "jsonrpc" if ODOO_MAJOR >= 19 else "json"


def sql_constraints(namespace, *specs):
    """Declare ``(key, definition, message)`` constraints in a model body."""
    if HAS_CONSTRAINT:
        for key, definition, message in specs:
            namespace["_%s" % key] = models.Constraint(definition, message)
    else:
        namespace["_sql_constraints"] = [tuple(spec) for spec in specs]


def has_field(env, model, field):
    return field in env[model]._fields


def aggregate(how):
    """Field parameter for the grouped total: ``group_operator`` was renamed ``aggregator`` in Odoo 18."""
    return {"aggregator" if ODOO_MAJOR >= 18 else "group_operator": how}


def ensure_access(records, operation):
    """Raise AccessError unless the user may do ``operation`` on every record (rights and rules)."""
    if ODOO_MAJOR >= 18:
        records.check_access(operation)
    else:
        records.check_access_rights(operation)
        records.check_access_rule(operation)


def can_access(records, operation):
    try:
        ensure_access(records, operation)
    except AccessError:
        return False
    return True
