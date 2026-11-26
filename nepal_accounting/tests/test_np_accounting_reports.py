import io
from datetime import date

import openpyxl

from odoo import Command
from odoo.tests import HttpCase, tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.addons.nepal_accounting.tools import bs_calendar


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestNpAccountingReports(AccountTestInvoicingCommon, HttpCase):

    @classmethod
    @AccountTestInvoicingCommon.setup_country('np')
    def setUpClass(cls):
        super().setUpClass()
        cls.ChartTemplate = cls.env['account.chart.template']
        cls.vat_sale = cls.ChartTemplate.ref('l10n_np_tax_sale_vat_13')
        cls.vat_purchase = cls.ChartTemplate.ref('l10n_np_tax_purchase_vat_13')
        cls.export_sale = cls.ChartTemplate.ref('l10n_np_tax_sale_export')
        cls.tds_15 = cls.ChartTemplate.ref('l10n_np_tax_purchase_tds_15')
        cls.partner_a.vat = '601111111'
        cls.partner_b.vat = '602222222'
        cls.bank_journal = cls.company_data['default_journal_bank']

        # FY 2082/83 runs from 2025-07-17 to 2026-07-16
        cls.invoice = cls._post_move('out_invoice', cls.partner_a, '2025-08-01', 10000, cls.vat_sale)
        cls.export_invoice = cls._post_move('out_invoice', cls.partner_b, '2025-09-15', 4000, cls.export_sale)
        cls.refund = cls._post_move('out_refund', cls.partner_a, '2025-10-01', 1000, cls.vat_sale)
        cls.bill = cls._post_move('in_invoice', cls.partner_b, '2025-08-05', 5000, cls.vat_purchase, ref='SUP-778')
        cls.env['account.payment.register'].with_context(
            active_model='account.move', active_ids=cls.invoice.ids,
        ).create({'payment_date': '2025-08-20', 'journal_id': cls.bank_journal.id})._create_payments()

        accounts = cls.env['account.account'].search(cls.env['account.account']._check_company_domain(cls.env.company))
        cls.rent = accounts.filtered(lambda a: a.code == '520200')
        cls.tds_payable = accounts.filtered(lambda a: a.code == '220200')
        cls.capital = accounts.filtered(lambda a: a.code == '310100')
        tds_repartition = cls.tds_15.invoice_repartition_line_ids.filtered(lambda line: line.repartition_type == 'tax')
        cls.rent_entry = cls.env['account.move'].create({
            'move_type': 'entry',
            'date': '2025-08-10',
            'ref': "Rent of Shrawan",
            'line_ids': [
                Command.create({'account_id': cls.rent.id, 'name': "Office rent", 'debit': 20000}),
                Command.create({
                    'account_id': cls.tds_payable.id, 'name': "TDS on rent", 'credit': 3000,
                    'partner_id': cls.partner_b.id, 'tax_repartition_line_id': tds_repartition.id,
                    'tax_base_amount': 20000,
                }),
                Command.create({'account_id': cls.bank_journal.default_account_id.id, 'name': "Rent paid", 'credit': 17000}),
            ],
        })
        cls.rent_entry.action_post()
        cls.capital_entry = cls.env['account.move'].create({
            'move_type': 'entry',
            'date': '2025-07-20',
            'line_ids': [
                Command.create({'account_id': cls.bank_journal.default_account_id.id, 'debit': 100000}),
                Command.create({'account_id': cls.capital.id, 'credit': 100000}),
            ],
        })
        cls.capital_entry.action_post()

    @classmethod
    def _post_move(cls, move_type, partner, invoice_date, price, tax, ref=None):
        move = cls.env['account.move'].create({
            'move_type': move_type,
            'partner_id': partner.id,
            'invoice_date': invoice_date,
            'ref': ref,
            'invoice_line_ids': [Command.create({
                'name': "Goods", 'quantity': 1, 'price_unit': price, 'tax_ids': [Command.set(tax.ids)],
            })],
        })
        move.action_post()
        return move

    def _report(self, report_type, **values):
        wizard = self.env['np.accounting.report'].create({
            'report_type': report_type, 'period_type': 'fiscal_year', 'fiscal_year': '2082', **values,
        })
        return wizard, wizard._get_report_data()

    def _column(self, data, label):
        return [column['label'] for column in data['columns']].index(label)

    def _total(self, data):
        return next(row for row in reversed(data['rows']) if row['style'] == 'total')['cells']

    def test_fiscal_year_periods(self):
        wizard, data = self._report('trial_balance')
        self.assertEqual((wizard.date_from, wizard.date_to), (date(2025, 7, 17), date(2026, 7, 16)))
        self.assertEqual(wizard.date_from_bs, '2082-04-01')
        self.assertTrue(data['period'].startswith('FY 2082/83: 2082-04-01 to 2083-03-'))
        wizard.write({'period_type': 'month', 'bs_month': '8'})
        self.assertEqual((wizard.date_from_bs, wizard.date_to_bs), ('2082-08-01', '2082-08-29'))
        self.assertEqual(bs_calendar.fiscal_year_of(date(2025, 7, 16)), 2081)

    def test_trial_balance_balances(self):
        _wizard, data = self._report('trial_balance')
        total = self._total(data)
        self.assertEqual(total[2:4], [0.0, 0.0], "no opening balance before the first entries")
        self.assertEqual(total[4], total[5], "debits equal credits")
        self.assertEqual(total[6], total[7], "closing debits equal closing credits")
        self.assertFalse(data['notes'])
        rows = {row['cells'][0]: row['cells'] for row in data['rows'] if row['style'] == 'line'}
        self.assertEqual(rows['220100'][7], 1170.0, "output VAT: 1300 - 130 on the credit note")
        self.assertEqual(rows['520200'][6], 20000.0)

    def test_profit_loss_and_balance_sheet_agree(self):
        _wizard, profit_loss = self._report('profit_loss')
        net = self._total(profit_loss)[1]
        # 10000 + 4000 - 1000 of sales, 5000 of purchases and 20000 of rent
        self.assertEqual(net, -12000.0)
        _wizard, balance_sheet = self._report('balance_sheet')
        self.assertFalse(balance_sheet['notes'], "assets equal equity and liabilities")
        rows = {row['cells'][0]: row['cells'][1] for row in balance_sheet['rows']}
        self.assertEqual(rows["Profit (Loss) for the Current Year"], -12000.0)
        self.assertEqual(rows["Total Assets"], rows["Total Equity and Liabilities"])

    def test_day_book(self):
        _wizard, data = self._report('day_book')
        headers = [row['cells'][0] for row in data['rows'] if row['style'] == 'header']
        self.assertIn('2082-04-25 BS (2025-08-10)', headers)
        total = self._total(data)
        self.assertEqual(total[5], total[6])
        entries = {row['cells'][0] for row in data['rows'] if row['style'] == 'line'}
        self.assertIn(self.rent_entry.name, entries)

    def test_bank_book_and_partner_ledger(self):
        _wizard, data = self._report('bank_book')
        closings = [row['cells'][8] for row in data['rows'] if row['style'] == 'total']
        # 100000 of capital - 17000 of rent on the bank account, and the 11300 received
        # still on the outstanding receipts account
        self.assertEqual(sorted(closings), [11300.0, 83000.0])
        _wizard, data = self._report('partner_ledger', partner_type='customer', partner_ids=[Command.set(self.partner_a.ids)])
        self.assertTrue(data['rows'][0]['cells'][0].endswith('(PAN 601111111)'))
        closing = next(row for row in data['rows'] if row['style'] == 'total')['cells']
        self.assertEqual(closing[8], -1130.0, "the credit note is still open")

    def _ledger_lines(self, data):
        return [row['cells'] for row in data['rows'] if row['style'] == 'line']

    def test_general_ledger_party_filter(self):
        _wizard, data = self._report('general_ledger', partner_ids=[Command.set(self.partner_a.ids)])
        lines = self._ledger_lines(data)
        self.assertTrue(lines)
        self.assertEqual({line[4] for line in lines}, {self.partner_a.name}, "only the party's journal items")
        accounts = {row['cells'][0].split()[0] for row in data['rows'] if row['style'] == 'header'}
        self.assertIn('120100', accounts)
        self.assertIn('410100', accounts)
        self.assertNotIn('520200', accounts, "the rent has no party")
        self.assertIn(f"Parties: {self.partner_a.display_name}", data['filters'])

    def test_general_ledger_party_type(self):
        _wizard, data = self._report('general_ledger', party_type='supplier')
        self.assertEqual({line[4] for line in self._ledger_lines(data)}, {self.partner_b.name})
        self.assertIn("Party type: Vendors", data['filters'])
        _wizard, data = self._report('general_ledger', party_type='customer')
        self.assertEqual({line[4] for line in self._ledger_lines(data)}, {self.partner_a.name, self.partner_b.name})

    def test_general_ledger_party_and_account_heads(self):
        receivable = self.company_data['default_account_receivable']
        _wizard, data = self._report(
            'general_ledger', partner_ids=[Command.set(self.partner_a.ids)], account_ids=[Command.set(receivable.ids)],
        )
        headers = [row['cells'][0] for row in data['rows'] if row['style'] == 'header']
        self.assertEqual(headers, [f"{receivable.code} {receivable.name}"])
        closing = next(row for row in data['rows'] if row['style'] == 'total')['cells']
        self.assertEqual(closing[8], -1130.0, "same as the partner ledger")
        self.assertIn(f"Account heads: {receivable.code} {receivable.name}", data['filters'])

    def test_general_ledger_employee_party_type(self):
        if 'hr.employee' not in self.env:
            self.skipTest("the Employees app is not installed")
        # Creating employees needs HR rights, which the accountant does not have
        employee = self.env['hr.employee'].sudo().create({'name': "Rusha Khanal", 'company_id': self.env.company.id})
        salaries = self.env['account.account'].search(
            self.env['account.account']._check_company_domain(self.env.company) + [('code', '=', '520100')],
        )
        entry = self.env['account.move'].create({
            'move_type': 'entry',
            'date': '2025-11-26',
            'line_ids': [
                Command.create({'account_id': salaries.id, 'partner_id': employee.work_contact_id.id, 'debit': 2000}),
                Command.create({'account_id': self.bank_journal.default_account_id.id, 'partner_id': employee.work_contact_id.id, 'credit': 2000}),
            ],
        })
        entry.action_post()
        _wizard, data = self._report('general_ledger', party_type='employee')
        self.assertEqual({line[4] for line in self._ledger_lines(data)}, {"Rusha Khanal"})
        self.assertEqual(sorted(line[6] for line in self._ledger_lines(data)), [0.0, 2000.0])

    def test_aged_receivable(self):
        _wizard, data = self._report('aged_receivable', period_type='custom', date_from='2025-07-17', date_to='2025-12-31')
        rows = {row['cells'][0]: row['cells'] for row in data['rows'] if row['style'] == 'line'}
        self.assertEqual(rows[self.partner_b.name][-1], 4000.0)
        self.assertEqual(rows[self.partner_a.name][-1], -1130.0)
        self.assertNotIn(self.invoice.amount_total, [cell for row in rows.values() for cell in row])

    def test_vat_registers_and_summary(self):
        _wizard, sales = self._report('vat_sales')
        rows = {row['cells'][1]: row['cells'] for row in sales['rows'] if row['style'] == 'line'}
        self.assertEqual(rows[self.invoice.name], ['2082-04-16', self.invoice.name, self.partner_a.name, '601111111', 11300.0, 0.0, 0.0, 10000.0, 1300.0])
        self.assertEqual(rows[self.export_invoice.name][4:], [4000.0, 0.0, 4000.0, 0.0, 0.0])
        self.assertEqual(rows[self.refund.name][4:], [-1130.0, 0.0, 0.0, -1000.0, -130.0])
        _wizard, purchases = self._report('vat_purchase')
        row = next(row for row in purchases['rows'] if row['style'] == 'line')['cells']
        self.assertEqual(row[1:4], ['SUP-778', self.partner_b.name, '602222222'])
        self.assertEqual(row[4:8], [5650.0, 0.0, 5000.0, 650.0])
        _wizard, summary = self._report('vat_summary')
        self.assertEqual(self._total(summary)[1:], [1170.0, 650.0, 520.0])

    def test_tds_report(self):
        _wizard, data = self._report('tds')
        row = next(row for row in data['rows'] if row['style'] == 'line')['cells']
        self.assertEqual(row[2:], [self.partner_b.name, '602222222', 'TDS 15%', 20000.0, 3000.0])

    def _accountant(self, login):
        return self.env['res.users'].create({
            'name': login, 'login': login, 'password': login,
            'group_ids': [Command.set(self.env.ref('account.group_account_manager').ids)],
            'company_id': self.env.company.id, 'company_ids': [Command.set(self.env.company.ids)],
        })

    def test_html_and_excel_outputs(self):
        wizard, _data = self._report('trial_balance')
        html = self.env['ir.actions.report']._render_qweb_html(
            'nepal_accounting.action_report_np_accounting_pdf', wizard.ids,
        )[0].decode()
        self.assertIn('Trial Balance', html)
        self.assertIn('2082-04-01', html)
        self.assertEqual(wizard.action_view()['report_type'], 'qweb-html')
        report = self.env['ir.actions.report']._get_report_from_name('nepal_accounting.report_np_accounting')
        self.assertEqual(report.paperformat_id.orientation, 'Landscape')
        accountant = self._accountant('np_accountant')
        wizard = self.env['np.accounting.report'].with_user(accountant).create({
            'report_type': 'trial_balance', 'fiscal_year': '2082',
        })
        self.authenticate(accountant.login, accountant.login)
        response = self.url_open(f'/nepal_accounting/report/xlsx/{wizard.id}')
        response.raise_for_status()
        sheet = openpyxl.load_workbook(io.BytesIO(response.content)).active
        self.assertEqual(sheet['A1'].value, 'Trial Balance')
        header = next(row[0].row for row in sheet.iter_rows() if row[0].value == 'CODE')
        rent = next(row for row in sheet.iter_rows(min_row=header + 1) if row[0].value == '520200')
        self.assertEqual(rent[6].value, 20000)
        self.assertEqual(rent[6].number_format, '#,##0.00;[Red](#,##0.00);"-"')
        self.assertEqual(sheet.freeze_panes, f'A{header + 1}')

    def test_presentation(self):
        wizard, trial_balance = self._report('trial_balance')
        self.assertEqual(trial_balance['category_label'], "Financial Statement")
        self.assertTrue(trial_balance['status']['ok'])
        self.assertEqual([card['label'] for card in trial_balance['summary']], ["Period Debit", "Period Credit", "Closing Debit", "Closing Credit"])
        self.assertTrue(trial_balance['signatures'])
        self.assertEqual(wizard._format_amount(-1234.5), "(1,234.50)")
        self.assertEqual(wizard._format_amount(0.0), "-")
        _wizard, profit_loss = self._report('profit_loss')
        net_row = profit_loss['rows'][-1]['display'][1]
        self.assertEqual(net_row, {'text': "(12,000.00)", 'class': 'np-num np-neg'})
        net = profit_loss['summary'][-1]
        self.assertEqual((net['label'], net['value'], net['tone'], net['text']), ("Net Loss", -12000.0, 'negative', "(12,000.00)"))
        _wizard, balance_sheet = self._report('balance_sheet')
        self.assertTrue(balance_sheet['status']['ok'])
        _wizard, vat = self._report('vat_summary')
        self.assertEqual(vat['summary'][-1]['label'], "VAT Payable")
        self.assertEqual(vat['summary'][-1]['value'], 520.0)
        _wizard, day_book = self._report('day_book')
        self.assertFalse(day_book['signatures'])
        self.assertEqual(day_book['category_label'], "Books of Account")
        html = self.env['ir.actions.report']._render_qweb_html(
            'nepal_accounting.action_report_np_accounting_pdf', wizard.ids,
        )[0].decode()
        for marker in ('np-card', 'np-status np-ok', 'Prepared by', 'Financial Statement'):
            self.assertIn(marker, html)

    def test_pdf_page_band(self):
        report = self.env['ir.actions.report']
        if not hasattr(report, '_prepare_wkhtmltopdf_html'):
            self.skipTest("the wkhtmltopdf engine module is not installed")
        wizard, _data = self._report('day_book')
        html = report._render_qweb_html(
            'nepal_accounting.action_report_np_accounting_pdf', wizard.ids, data={'report_type': 'pdf'},
        )[0]
        _bodies, res_ids, header, footer, _args = report._prepare_wkhtmltopdf_html(html, report_model='np.accounting.report')
        self.assertEqual(res_ids, wizard.ids)
        self.assertIsNone(footer)
        self.assertIn(self.env.company.name, header)
        self.assertIn('Day Book', header)
        self.assertIn('class="topage"', header)

    def test_other_users_cannot_download_a_report(self):
        wizard, _data = self._report('trial_balance')
        other = self._accountant('other_np_accountant')
        self.authenticate(other.login, other.login)
        response = self.url_open(f'/nepal_accounting/report/xlsx/{wizard.id}')
        self.assertNotEqual(response.status_code, 200)
