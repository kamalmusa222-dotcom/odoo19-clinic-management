import { Component, onMounted, onWillStart, onWillUnmount, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { formatCurrency } from "@web/core/currency";
import { Layout } from "@web/search/layout";
import { _t } from "@web/core/l10n/translation";

const STATE_LABELS = {
    draft: _t("Requested"),
    confirmed: _t("Confirmed"),
    arrived: _t("Waiting"),
    in_consultation: _t("In Consultation"),
};

export class ClinicDashboard extends Component {
    static template = "clinic_management.Dashboard";
    static components = { Layout };
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.state = useState({ data: null, loading: false });
        onWillStart(() => this.load());
        onMounted(() => {
            this.timer = setInterval(() => this.load(), 30000);
        });
        onWillUnmount(() => clearInterval(this.timer));
    }

    async load() {
        this.state.loading = true;
        try {
            this.state.data = await this.orm.call("clinic.dashboard", "get_dashboard_data", []);
        } finally {
            this.state.loading = false;
        }
    }

    get greeting() {
        const hour = new Date().getHours();
        if (hour < 12) {
            return _t("Good morning");
        }
        if (hour < 18) {
            return _t("Good afternoon");
        }
        return _t("Good evening");
    }

    get progressStyle() {
        const k = this.state.data.kpis;
        const pct = k.today_total ? Math.round((k.done / k.today_total) * 100) : 0;
        return `background: conic-gradient(var(--cl-accent) 0 ${pct}%, var(--cl-track) ${pct}% 100%)`;
    }

    get progressPct() {
        const k = this.state.data.kpis;
        return k.today_total ? Math.round((k.done / k.today_total) * 100) : 0;
    }

    stateLabel(state) {
        return STATE_LABELS[state] || state;
    }

    format(amount) {
        return formatCurrency(amount || 0, this.state.data.currency_id);
    }

    barStyle(value, list) {
        const max = Math.max(1, ...list.map((x) => x.value));
        return `height: ${Math.max(3, Math.round((value / max) * 100))}%`;
    }

    shareStyle(value, list) {
        const max = Math.max(1, ...list.map((x) => x.count));
        return `width: ${Math.max(4, Math.round((value / max) * 100))}%`;
    }

    doctorStyle(doc) {
        const pct = doc.total ? Math.round((doc.done / doc.total) * 100) : 0;
        return `width: ${pct}%`;
    }

    open(xmlId, options = {}) {
        this.action.doAction(xmlId, options);
    }

    openAppointment(id) {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "clinic.appointment",
            res_id: id,
            views: [[false, "form"]],
        });
    }

    newAppointment() {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "clinic.appointment",
            views: [[false, "form"]],
            target: "current",
        });
    }

    newPatient() {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "clinic.patient",
            views: [[false, "form"]],
            target: "current",
        });
    }

    async checkIn(id) {
        await this.orm.call("clinic.appointment", "action_check_in", [[id]]);
        await this.load();
    }

    async callPatient(id) {
        await this.orm.call("clinic.appointment", "action_call", [[id]]);
        await this.load();
    }
}

registry.category("actions").add("clinic_management.dashboard", ClinicDashboard);
