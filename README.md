# Field Visits with GPS

Plan customer visits and check in from the phone. Free, LGPL-3, for Odoo 17, 18, 19 and 20, Community and Enterprise.
Published by [Scidecs](https://www.scidecs.com).

## What it does

- **Plan**: visits for a customer or a lead, with date, time, purpose and stop order. Start from Field Visits, a lead, a customer or a meeting.
- **Check in and out** in the phone's browser: server time, position and the accuracy the phone reports. Outcome, notes, photo and a follow-up activity on the lead or customer.
- **Manage**: list, calendar, map links, planned against done, missed visits, and check-ins that are far from the customer or have no location.

## Set-up

1. Copy the `scidecs_field_visits` folder of your Odoo version's branch to your addons folder, restart Odoo and install the app.
2. Serve Odoo over **HTTPS**. Browsers do not share a location on plain http (except on localhost).
3. Give salespeople a Sales role and put them in a sales team with a team leader.
4. *Field Visits > Configuration > Settings*: days until locations are erased (90), what counts as near (500 m), map website.

Distance needs coordinates on the customer. Use Odoo's *Geo Localization*, or *Use this check-in as the customer's position* on a visit.

## Who sees what

| Role | Visits |
|---|---|
| Sales user (Own Documents or All Documents) | Own visits |
| Team leader | Own visits and those of people whose main sales team they lead |
| Sales administrator | All visits of their companies |

The team is stored when the visit is assigned, so a later team change does not open old visits to a new leader.
Only the salesperson can check in. Nobody can edit times, positions or status, by screen, import or API.

## Privacy

- One position at check-in, one at check-out. No background tracking. The screen says so next to the button.
- A daily job erases coordinates, accuracy and distance after the retention period. Times, notes, photos and the near/far result stay. Backups are not changed.
- Photos are re-saved without metadata, because phones store GPS coordinates inside them.
- Map links contact Google Maps or OpenStreetMap only when clicked.

Tell your staff, and check the rules on employee location data where you work.

## Limits

- Positions come from the phone and **can be faked**.
- Needs an internet connection. No offline mode, route optimisation, live map, mileage or attendance.
- Distance is a straight line.
- Photos: JPG, PNG, GIF or BMP. WebP and HEIC are refused with a message.
- Not tested on physical phones, in the Odoo mobile app or on Enterprise.

## Development

`scripts/make_series.py <17|18|19|20> <dest>` writes the module in the form each Odoo version needs. The source is in 19.0 form.

## Usage reporting and update alerts

The app sends nothing until an administrator allows it. After an install or upgrade from Apps, an administrator is asked once:
*Allow* or *No thanks*. Leaving the page counts as no. The answer can be changed in *Field Visits > Updates & Alerts*.

If allowed, the app sends Scidecs a short report once a day and shows new versions and critical fixes on that screen. The report contains
an install ID, the Odoo address, company names and country, Odoo and app versions, user counts, record counts for this app and an alert contact if you entered one.
Never locations, employees, customers, visit notes or photos. Scidecs may look up public information about your company to understand who uses its apps.
Privacy policy: https://www.scidecs.com/privacy

Each administrator gets one to-do per new version, removed after the upgrade.
