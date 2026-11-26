from odoo import api, models


class ReportNpAccounting(models.AbstractModel):
    _name = 'report.nepal_accounting.report_np_accounting'
    _description = "Nepal Accounting Report Rendering"

    @api.model
    def _get_report_values(self, docids, data=None):
        wizards = self.env['np.accounting.report'].browse(docids)
        return {
            'doc_ids': docids,
            'doc_model': 'np.accounting.report',
            'docs': wizards,
            'reports': {wizard.id: wizard._get_report_data() for wizard in wizards},
        }
