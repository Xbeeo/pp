/** @odoo-module **/

import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { rpc } from "@web/core/network/rpc";
// Odoo 19 exports the standard url builder, so we no longer need our own copy
import { getReportUrl } from "@web/webclient/actions/reports/utils";
import { PdfOptionsModal } from "./PdfOptionsModal";

// One hidden iframe is reused for every "Print" click
let iframeForReport;

function printPdf(url, callback) {
    let iframe = iframeForReport;
    if (!iframe) {
        // Create the hidden iframe only the first time
        iframe = iframeForReport = document.createElement("iframe");
        iframe.className = "pdfIframe";
        document.body.appendChild(iframe);
        iframe.style.display = "none";
        iframe.onload = function () {
            // Small delay so the PDF viewer inside the iframe is ready before printing
            setTimeout(function () {
                iframe.focus();
                iframe.contentWindow.print();
                URL.revokeObjectURL(url);
                callback();
            }, 1);
        };
    }
    // Loading the url inside the iframe triggers onload -> print dialog
    iframe.src = url;
}

// Cache the wkhtmltopdf status promise so the server is asked only once per page load
let wkhtmltopdfStateProm;

registry
    .category("ir.actions.report handlers")
    .add("pdf_report_options_handler", async function (action, options, env) {
        let { default_print_option, report_type } = action;
        // Only PDF reports are handled here; "download" is the standard Odoo behaviour,
        // so returning false lets Odoo continue with its normal download flow
        if (report_type !== "qweb-pdf" || default_print_option === "download") {
            return false;
        }
        // No default configured on the report -> ask the user with a popup
        if (!default_print_option) {
            let removeDialog;
            default_print_option = await new Promise((resolve) => {
                removeDialog = env.services.dialog.add(
                    PdfOptionsModal,
                    {
                        onSelectOption: (option) => resolve(option),
                    },
                    {
                        // Closing the popup with X / Esc resolves "close"
                        onClose: () => resolve("close"),
                    }
                );
            });
            removeDialog();
            // User cancelled: tell Odoo the action is handled so nothing else happens
            if (default_print_option === "close") {
                return true;
            }
            // User chose Download: let Odoo do its normal download
            if (default_print_option === "download") {
                return false;
            }
        }

        // Check wkhtmltopdf state before proceeding (same RPC Odoo uses itself)
        if (!wkhtmltopdfStateProm) {
            wkhtmltopdfStateProm = rpc("/report/check_wkhtmltopdf");
        }
        const state = await wkhtmltopdfStateProm;
        if (!["upgrade", "ok"].includes(state)) {
            // PDF cannot be generated: return false so Odoo's own flow shows the
            // proper warning and falls back to the HTML version of the report
            return false;
        }
        if (state === "upgrade") {
            // PDF works but the wkhtmltopdf version is old: warn the user like Odoo does
            env.services.notification.add(
                _t(
                    "You should upgrade your version of Wkhtmltopdf to at least 0.12.0 in order to get a correct display of headers and footers as well as support for table-breaking between pages."
                ),
                { sticky: true, title: _t("Report") }
            );
        }

        const url = getReportUrl(action, "pdf");
        if (default_print_option === "print") {
            // Block the screen until the print dialog is shown
            env.services.ui.block();
            printPdf(url, () => {
                env.services.ui.unblock();
            });
        }
        if (default_print_option === "open") {
            // Open the PDF in a new browser tab
            window.open(url);
        }
        // true = we handled the report, Odoo must not download it again
        return true;
    });
