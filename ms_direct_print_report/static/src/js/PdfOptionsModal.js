/** @odoo-module */

import { _t } from "@web/core/l10n/translation";
import { Dialog } from "@web/core/dialog/dialog";
import { Component } from "@odoo/owl";

export class PdfOptionsModal extends Component {
    // Template that contains the Print / Download / Open buttons
    static template = "ms_direct_print_report.ButtonOptions";
    // Dialog must be registered here so the template can use <Dialog/>
    static components = { Dialog };
    // Accept any props (the dialog service also passes `close`)
    static props = ["*"];

    setup() {
        this.title = _t("What do you want to do?");
    }

    executePdfAction(option) {
        // Send the chosen option ('print' / 'download' / 'open') back to the handler
        this.props.onSelectOption(option);
    }
}
