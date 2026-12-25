/** @odoo-module **/
import * as owl from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

const GEO_OPTIONS = { enableHighAccuracy: true, timeout: 20000, maximumAge: 0 };
const GEO_ERRORS = { 1: "denied", 2: "unavailable", 3: "timeout" };

/** One position, asked for once. The app never calls watchPosition and never runs in the background. */
export function readPosition() {
    return new Promise((resolve) => {
        if (!window.isSecureContext) {
            return resolve({ error: "insecure" });
        }
        if (!navigator.geolocation) {
            return resolve({ error: "unsupported" });
        }
        navigator.geolocation.getCurrentPosition(
            ({ coords }) =>
                resolve({
                    position: {
                        latitude: coords.latitude,
                        longitude: coords.longitude,
                        accuracy: coords.accuracy,
                    },
                }),
            (error) => resolve({ error: GEO_ERRORS[error.code] || "unavailable" }),
            GEO_OPTIONS
        );
    });
}

export class FieldVisitCheck extends owl.Component {
    static template = "scidecs_field_visits.VisitCheck";

    setup() {
        if (owl.useProps) {
            this.props = owl.useProps(); // Owl 3 (Odoo 20)
        }
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.state = (owl.proxy || owl.useState)({ busy: false, error: false, reason: "" });
    }

    get data() {
        return this.props.record.data;
    }

    get isCheckIn() {
        return this.data.state === "planned";
    }

    get buttonLabel() {
        if (this.state.busy) {
            return _t("Getting your location…");
        }
        return this.isCheckIn ? _t("Check in") : _t("Check out");
    }

    get withoutLocationLabel() {
        return this.isCheckIn ? _t("Check in without location") : _t("Check out without location");
    }

    get privacyText() {
        const days = this.data.retention_days;
        const base = _t(
            "Your location is recorded once when you tap Check in and once when you tap Check out. Never in between, never in the background."
        );
        const kept = days
            ? _t("You, your team leader and sales administrators can see it. It is erased after %s days.", days)
            : _t("You, your team leader and sales administrators can see it.");
        return `${base} ${kept}`;
    }

    get errorText() {
        return {
            denied: _t(
                "Location permission is refused for this website. Allow it in your browser's site settings and try again."
            ),
            unavailable: _t("Your phone could not find its position. Check that location is switched on."),
            timeout: _t("Finding your position took too long. Try again near a window or outdoors."),
            insecure: _t("Browsers share a location only on a secure (https) address. Tell your administrator."),
            unsupported: _t("This browser can't share a location."),
        }[this.state.error];
    }

    onReason(ev) {
        this.state.reason = ev.target.value;
    }

    async _ready() {
        const record = this.props.record;
        if (!(await record.save())) {
            return false; // the form marks the missing fields
        }
        if (!this.isCheckIn && !this.data.outcome_id) {
            this.notification.add(_t("Choose the outcome of the visit before you check out."), { type: "warning" });
            return false;
        }
        return true;
    }

    async _send(position, reason, error) {
        const record = this.props.record;
        const method = this.isCheckIn ? "check_in" : "check_out";
        await this.orm.call("field.visit", method, [[record.resId]], {
            position: position || false,
            reason: reason || false,
            gps_error: error || false,
        });
        this.notification.add(method === "check_in" ? _t("Checked in.") : _t("Checked out. Visit done."), {
            type: "success",
        });
        this.state.error = false;
        this.state.reason = "";
        await record.load();
    }

    async _run(action) {
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        try {
            if (await this._ready()) {
                await action();
            }
        } finally {
            this.state.busy = false;
        }
    }

    onCheck() {
        return this._run(async () => {
            const { position, error } = await readPosition();
            if (error) {
                this.state.error = error;
                return;
            }
            await this._send(position);
        });
    }

    onCheckWithoutLocation() {
        const reason = this.state.reason.trim();
        if (!reason) {
            this.notification.add(_t("Say why there is no location."), { type: "warning" });
            return;
        }
        return this._run(() => this._send(null, reason, this.state.error));
    }
}
if (!owl.useProps) {
    FieldVisitCheck.props = ["*"]; // Owl 2 (Odoo 18 and 19)
}

registry.category("view_widgets").add("field_visit_check", {
    component: FieldVisitCheck,
    fieldDependencies: [
        { name: "state", type: "selection" },
        { name: "outcome_id", type: "many2one" },
        { name: "retention_days", type: "integer" },
    ],
});
