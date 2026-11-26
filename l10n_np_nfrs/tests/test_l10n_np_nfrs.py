from odoo import Command
from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nNp(AccountTestInvoicingCommon):

    @classmethod
    @AccountTestInvoicingCommon.setup_country('np')
    def setUpClass(cls):
        super().setUpClass()

    def test_chart_and_defaults(self):
        company = self.env.company
        self.assertEqual(company.chart_template, 'np')
        self.assertEqual(company.account_sale_tax_id.amount, 13)
        self.assertEqual(company.account_purchase_tax_id.amount, 13)
        self.assertEqual(company.fiscalyear_last_month, '7')
        self.assertEqual(self.env.ref('base.np').vat_label, 'PAN')
        tds = self.env['account.chart.template'].ref('l10n_np_tax_purchase_tds_1_5')
        self.assertTrue(tds.is_withholding_tax)
        self.assertEqual(tds.amount, -1.5)

    def test_invoice_with_vat_13(self):
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner_a.id,
            'invoice_date': '2025-11-26',
            'invoice_line_ids': [Command.create({
                'name': "Desk",
                'quantity': 2,
                'price_unit': 5000,
                'tax_ids': [Command.set(self.env.company.account_sale_tax_id.ids)],
            })],
        })
        invoice.action_post()
        self.assertEqual(invoice.amount_untaxed, 10000)
        self.assertEqual(invoice.amount_tax, 1300)
        vat_line = invoice.line_ids.filtered('tax_line_id')
        self.assertEqual(vat_line.account_id.code, '220100')

    def test_export_fiscal_position_maps_vat_to_zero_rated(self):
        export = self.env['account.chart.template'].ref('l10n_np_fiscal_position_export')
        vat = self.env['account.chart.template'].ref('l10n_np_tax_sale_vat_13')
        self.assertEqual(export.map_tax(vat).amount, 0)
        self.assertEqual(export.map_tax(vat).tax_group_id.name, 'Zero-rated (Export)')
