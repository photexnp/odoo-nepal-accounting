from odoo import models


class IrActionsReport(models.Model):
    _inherit = 'ir.actions.report'

    def _prepare_wkhtmltopdf_html(self, html, report_model=False):
        # Odoo's header switching leaves the header blank after the first page of long
        # reports with this wkhtmltopdf: give these reports a standalone page band instead.
        bodies, res_ids, header, footer, paperformat_args = super()._prepare_wkhtmltopdf_html(html, report_model=report_model)
        if report_model == 'np.accounting.report' and res_ids and res_ids[0]:
            wizard = self.env['np.accounting.report'].browse(res_ids[0])
            header = str(self.env['ir.qweb']._render('nepal_accounting.report_np_accounting_page_band', {
                'company': wizard.company_id,
                'title': wizard._get_report_title(),
                'period': wizard.with_company(wizard.company_id)._period_label(),
            }))
            footer = None
        return bodies, res_ids, header, footer, paperformat_args
