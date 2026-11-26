from collections import defaultdict
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import format_date, format_datetime
from odoo.tools.misc import formatLang

from odoo.addons.nepal_accounting.tools import bs_calendar

REPORT_TYPES = [
    ('trial_balance', "Trial Balance"),
    ('profit_loss', "Profit and Loss"),
    ('balance_sheet', "Balance Sheet"),
    ('general_ledger', "General Ledger"),
    ('day_book', "Day Book"),
    ('cash_book', "Cash Book"),
    ('bank_book', "Bank Book"),
    ('partner_ledger', "Partner Ledger"),
    ('aged_receivable', "Aged Receivables"),
    ('aged_payable', "Aged Payables"),
    ('vat_sales', "VAT Sales Register"),
    ('vat_purchase', "VAT Purchase Register"),
    ('vat_summary', "VAT Summary"),
    ('tds', "TDS Report"),
]
# Reports that show a position at the end date instead of the movements of a period
AS_OF_REPORTS = {'balance_sheet', 'aged_receivable', 'aged_payable'}
PARTY_FILTER_REPORTS = {'general_ledger', 'partner_ledger', 'aged_receivable', 'aged_payable', 'vat_sales', 'vat_purchase', 'tds'}
BALANCE_SHEET_GROUPS = ('asset', 'liability', 'equity')
PROFIT_LOSS_GROUPS = ('income', 'expense')
# Category of each report, shown above its title
REPORT_CATEGORIES = {
    'trial_balance': 'statement', 'profit_loss': 'statement', 'balance_sheet': 'statement',
    'general_ledger': 'book', 'day_book': 'book', 'cash_book': 'book', 'bank_book': 'book',
    'partner_ledger': 'partner', 'aged_receivable': 'partner', 'aged_payable': 'partner',
    'vat_sales': 'tax', 'vat_purchase': 'tax', 'vat_summary': 'tax', 'tds': 'tax',
}
AGING_BUCKETS = [(None, 0, "Not Due"), (1, 30, "1-30"), (31, 60, "31-60"), (61, 90, "61-90"), (91, 120, "91-120"), (121, None, "Older")]


def _text(label):
    return {'label': label, 'type': 'text'}


def _amount(label):
    return {'label': label, 'type': 'amount'}


def _row(cells, style='line', level=0):
    return {'cells': cells, 'style': style, 'level': level}


class NpAccountingReport(models.TransientModel):
    _name = 'np.accounting.report'
    _description = "Nepal Accounting Report"

    report_type = fields.Selection(REPORT_TYPES, required=True, default='trial_balance')
    company_id = fields.Many2one(
        'res.company', required=True, default=lambda self: self.env.company,
        domain=lambda self: [('id', 'in', self.env.companies.ids)],
    )
    currency_id = fields.Many2one(related='company_id.currency_id')
    period_type = fields.Selection(
        [('fiscal_year', "Fiscal Year"), ('month', "Month"), ('custom', "Custom Dates")],
        required=True, default='fiscal_year',
    )
    fiscal_year = fields.Selection(
        selection='_selection_fiscal_year', required=True,
        default=lambda self: str(bs_calendar.fiscal_year_of(fields.Date.context_today(self))),
    )
    bs_month = fields.Selection(
        [(str(month), name) for month, name in enumerate(bs_calendar.MONTH_NAMES, start=1)],
        string="Month",
        default=lambda self: str(bs_calendar.to_bs(fields.Date.context_today(self))[1]),
    )
    date_from = fields.Date(string="From", compute='_compute_dates', store=True, readonly=False, required=True, precompute=True)
    date_to = fields.Date(string="To", compute='_compute_dates', store=True, readonly=False, required=True, precompute=True)
    date_from_bs = fields.Char(string="From (BS)", compute='_compute_dates_bs')
    date_to_bs = fields.Char(string="To (BS)", compute='_compute_dates_bs')
    target_move = fields.Selection(
        [('posted', "Posted Entries"), ('all', "All Entries")], string="Entries", required=True, default='posted',
    )
    journal_ids = fields.Many2many('account.journal', string="Journals", domain="[('company_id', '=', company_id)]")
    account_ids = fields.Many2many('account.account', string="Account Heads")
    partner_ids = fields.Many2many('res.partner', string="Partners")
    party_type = fields.Selection(selection='_selection_party_type', string="Party Type", default='all', required=True)
    employee_partner_ids = fields.Many2many('res.partner', compute='_compute_employee_partner_ids')
    partner_type = fields.Selection(
        [('customer', "Receivable"), ('supplier', "Payable"), ('both', "Receivable and Payable")],
        string="Partner Accounts", default='both', required=True,
    )
    show_zero_balance = fields.Boolean(string="Show Accounts Without Balance")
    is_as_of_report = fields.Boolean(compute='_compute_is_as_of_report')

    def _selection_party_type(self):
        types = [('all', self.env._("All Parties")), ('customer', self.env._("Customers")), ('supplier', self.env._("Vendors"))]
        # Employees are partners through the Employees app, which this app does not require
        if 'hr.employee' in self.env:
            types.append(('employee', self.env._("Employees")))
        return types

    @api.depends('company_id')
    def _compute_employee_partner_ids(self):
        for wizard in self:
            wizard.employee_partner_ids = wizard._get_employee_partners()

    def _get_employee_partners(self):
        if 'hr.employee' not in self.env:
            return self.env['res.partner']
        employees = self.env['hr.employee'].with_context(active_test=False).search([('company_id', '=', self.company_id.id)])
        return employees.work_contact_id

    def _selection_fiscal_year(self):
        current = bs_calendar.fiscal_year_of(fields.Date.context_today(self))
        first = max(bs_calendar.BS_MIN_YEAR, current - 10)
        last = min(bs_calendar.BS_MAX_YEAR - 1, current + 1)
        return [(str(year), f"FY {bs_calendar.fiscal_year_label(year)}") for year in range(last, first - 1, -1)]

    @api.depends('period_type', 'fiscal_year', 'bs_month')
    def _compute_dates(self):
        for wizard in self:
            if wizard.period_type == 'custom' and wizard.date_from and wizard.date_to:
                continue
            fiscal_year = int(wizard.fiscal_year)
            date_from, date_to = bs_calendar.fiscal_year_range(fiscal_year)
            if wizard.period_type == 'month' and wizard.bs_month:
                month = int(wizard.bs_month)
                year = fiscal_year + (month < bs_calendar.FISCAL_YEAR_FIRST_MONTH)
                date_from, date_to = bs_calendar.month_range(year, month)
            wizard.date_from, wizard.date_to = date_from, date_to

    @api.depends('date_from', 'date_to')
    def _compute_dates_bs(self):
        for wizard in self:
            wizard.date_from_bs = bs_calendar.format_bs(wizard.date_from)
            wizard.date_to_bs = bs_calendar.format_bs(wizard.date_to)

    @api.depends('report_type')
    def _compute_is_as_of_report(self):
        for wizard in self:
            wizard.is_as_of_report = wizard.report_type in AS_OF_REPORTS

    # -------------------------------------------------------------------------
    # Actions
    # -------------------------------------------------------------------------

    def action_view(self):
        # The PDF report, shown in the web client: one report action, so printing from
        # the view finds the landscape paper format
        return {**self._report_action('nepal_accounting.action_report_np_accounting_pdf'), 'report_type': 'qweb-html'}

    def action_print(self):
        return self._report_action('nepal_accounting.action_report_np_accounting_pdf')

    def action_excel(self):
        self.ensure_one()
        self._check_period()
        return {
            'type': 'ir.actions.act_url',
            'url': f'/nepal_accounting/report/xlsx/{self.id}',
            'target': 'download',
        }

    def _report_action(self, xmlid):
        self.ensure_one()
        self._check_period()
        # Internal reports: no need to configure the company's document layout first
        return self.env.ref(xmlid).report_action(self, config=False)

    def _check_period(self):
        if self.date_from > self.date_to:
            raise UserError(self.env._("The start date must be before the end date."))
        for date in (self.date_from, self.date_to):
            if not bs_calendar.to_bs(date):
                raise UserError(self.env._(
                    "Dates must be between %(first)s and %(last)s.",
                    first=bs_calendar.from_bs(bs_calendar.BS_MIN_YEAR, 1, 1),
                    last=bs_calendar.from_bs(bs_calendar.BS_MAX_YEAR, 12, bs_calendar.days_in_month(bs_calendar.BS_MAX_YEAR, 12)),
                ))

    # -------------------------------------------------------------------------
    # Report data
    # -------------------------------------------------------------------------

    def _get_report_data(self):
        """Returns the report as a title, columns and rows, for the HTML, PDF and Excel outputs."""
        self.ensure_one()
        self._check_period()
        if self.company_id not in self.env.companies:
            raise UserError(self.env._("You can only print reports of the companies you are working in."))
        report = self.with_company(self.company_id)
        data = getattr(report, f'_report_{report.report_type}')()
        category = REPORT_CATEGORIES[report.report_type]
        now = fields.Datetime.now()
        summary, status = report._report_summary(data)
        for row in data['rows']:
            row['display'] = [
                report._display_cell(cell, column['type']) for cell, column in zip(row['cells'], data['columns'])
            ]
        return {
            'title': report._get_report_title(),
            'category': category,
            'category_label': report._category_labels()[category],
            'company': report.company_id,
            'period': report._period_label(),
            'filters': report._filter_labels(),
            'columns': data['columns'],
            'rows': data['rows'],
            'notes': data.get('notes', []),
            'summary': summary,
            'status': status,
            'signatures': category == 'statement',
            'printed': self.env._(
                "Printed on %(bs)s BS (%(ad)s) by %(user)s",
                bs=bs_calendar.format_bs(fields.Date.context_today(self, now)),
                ad=format_datetime(self.env, now, dt_format='short'), user=self.env.user.name,
            ),
        }

    def _get_report_title(self):
        return dict(self._fields['report_type']._description_selection(self.env))[self.report_type]

    def _category_labels(self):
        return {
            'statement': self.env._("Financial Statement"),
            'book': self.env._("Books of Account"),
            'partner': self.env._("Partner Report"),
            'tax': self.env._("Tax Report (IRD)"),
        }

    # Presentation --------------------------------------------------------------

    def _format_amount(self, amount):
        """Accounting style: (1,234.00) for negative amounts, a dash for zero."""
        if not self.currency_id.round(amount):
            return "-"
        text = formatLang(self.env, abs(amount), digits=self.currency_id.decimal_places)
        return f"({text})" if amount < 0 else text

    def _display_cell(self, cell, column_type):
        if cell is None:
            return {'text': '', 'class': ''}
        if column_type != 'amount':
            return {'text': str(cell), 'class': ''}
        css = 'np-num'
        if not self.currency_id.round(cell):
            css += ' np-zero'
        elif cell < 0:
            css += ' np-neg'
        return {'text': self._format_amount(cell), 'class': css}

    def _card(self, label, value, tone='neutral', count=False):
        return {
            'label': label,
            'value': value,
            'text': f"{value:,}" if count else self._format_amount(value),
            'tone': tone,
            'count': count,
        }

    def _report_summary(self, data):
        """Key figures of the report, shown as cards above it, and whether it balances."""
        rows, _ = data['rows'], self.env._
        totals = [row['cells'] for row in rows if row['style'] == 'total']
        subtotals = [row['cells'] for row in rows if row['style'] == 'subtotal']
        lines = [row['cells'] for row in rows if row['style'] == 'line']
        headers = [row['cells'] for row in rows if row['style'] == 'header']
        report_type = self.report_type
        summary, status = [], None

        def balanced(difference, ok_label):
            difference = self._round(difference)
            if difference:
                return {'ok': False, 'label': _("Out of balance by %s", self._format_amount(difference))}
            return {'ok': True, 'label': ok_label}

        def tone(value):
            return 'positive' if value > 0 else 'negative' if value < 0 else 'neutral'

        if report_type == 'trial_balance' and totals:
            total = totals[-1]
            summary = [
                self._card(_("Period Debit"), total[4]), self._card(_("Period Credit"), total[5]),
                self._card(_("Closing Debit"), total[6], 'primary'), self._card(_("Closing Credit"), total[7], 'primary'),
            ]
            status = balanced(total[6] - total[7], _("Balanced: total debits equal total credits"))
        elif report_type == 'profit_loss' and len(subtotals) >= 6:
            revenue, cost, _other_income, expenses, depreciation, finance = (row[1] for row in subtotals[:6])
            net = totals[-1][1]
            summary = [
                self._card(_("Revenue"), revenue, 'primary'),
                self._card(_("Gross Profit"), totals[0][1], tone(totals[0][1])),
                self._card(_("Total Expenses"), self._round(cost + expenses + depreciation + finance)),
                self._card(_("Net Profit") if net >= 0 else _("Net Loss"), net, tone(net)),
            ]
        elif report_type == 'balance_sheet' and totals and subtotals:
            assets, equity_liabilities, equity = totals[0][1], totals[-1][1], subtotals[-1][1]
            summary = [
                self._card(_("Total Assets"), assets, 'primary'),
                self._card(_("Total Liabilities"), self._round(equity_liabilities - equity)),
                self._card(_("Total Equity"), equity, tone(equity)),
            ]
            status = balanced(assets - equity_liabilities, _("Balanced: assets equal equity and liabilities"))
        elif report_type in ('general_ledger', 'cash_book', 'bank_book', 'partner_ledger'):
            debit_label, credit_label = data['columns'][6]['label'], data['columns'][7]['label']
            closing = sum(row[8] for row in totals)
            summary = [
                self._card(_("Parties") if report_type == 'partner_ledger' else _("Accounts"), len(headers), count=True),
                self._card(_("Total %s", debit_label), self._round(sum(row[6] for row in totals))),
                self._card(_("Total %s", credit_label), self._round(sum(row[7] for row in totals))),
                # Over all the accounts of a ledger, the balances net to zero
                self._card(_("Net Balance") if report_type == 'general_ledger' else _("Closing Balance"), self._round(closing), 'primary'),
            ]
        elif report_type == 'day_book' and totals:
            entries = sum(1 for row in lines if row[0])
            summary = [
                self._card(_("Days"), len(headers), count=True), self._card(_("Entries"), entries, count=True),
                self._card(_("Total Debit"), totals[-1][5], 'primary'), self._card(_("Total Credit"), totals[-1][6], 'primary'),
            ]
            status = balanced(totals[-1][5] - totals[-1][6], _("Balanced: every entry has equal debits and credits"))
        elif report_type in ('aged_receivable', 'aged_payable') and totals:
            buckets = totals[-1][2:8]
            overdue_90 = self._round(buckets[4] + buckets[5])
            summary = [
                self._card(_("Total Open"), totals[-1][8], 'primary'),
                self._card(_("Not Due"), buckets[0], 'positive' if buckets[0] else 'neutral'),
                self._card(_("Overdue up to 90 Days"), self._round(buckets[1] + buckets[2] + buckets[3])),
                self._card(_("Overdue over 90 Days"), overdue_90, 'negative' if overdue_90 else 'neutral'),
            ]
        elif report_type == 'vat_sales' and totals:
            total = totals[-1]
            summary = [
                self._card(_("Invoices"), len(lines), count=True),
                self._card(_("Taxable Sales"), total[7]), self._card(_("VAT Collected"), total[8], 'primary'),
                self._card(_("Total Sales"), total[4]),
            ]
        elif report_type == 'vat_purchase' and totals:
            total = totals[-1]
            summary = [
                self._card(_("Bills"), len(lines), count=True),
                self._card(_("Taxable Purchases"), self._round(total[6] + total[8])),
                self._card(_("Input VAT"), self._round(total[7] + total[9]), 'primary'),
                self._card(_("Total Purchases"), total[4]),
            ]
        elif report_type == 'vat_summary' and totals:
            output_vat, input_vat, net = totals[-1][1:4]
            summary = [
                self._card(_("Output VAT"), output_vat), self._card(_("Input VAT"), input_vat),
                self._card(_("VAT Payable") if net >= 0 else _("VAT Refundable"), abs(net), 'negative' if net > 0 else 'positive'),
            ]
        elif report_type == 'tds':
            sections = {}
            current = None
            for row in rows:
                if row['style'] == 'header':
                    current = row['cells'][0]
                elif row['style'] == 'total':
                    sections[current] = row['cells']
            payable, receivable = [
                next((cells for title, cells in sections.items() if title == label), None)
                for label in (_("TDS Deducted from Payments (Payable)"), _("TDS Deducted by Customers (Receivable)"))
            ]
            summary = [
                self._card(_("Deductions"), len(lines), count=True),
                self._card(_("Taxable Amount"), self._round(sum(cells[5] for cells in sections.values()))),
                self._card(_("TDS Payable"), payable[6] if payable else 0.0, 'primary'),
                self._card(_("TDS Receivable"), receivable[6] if receivable else 0.0),
            ]
        return summary, status

    def _filter_labels(self):
        """The filters applied to the report, written in its header."""
        labels = []
        if self.target_move == 'all':
            labels.append(self.env._("Entries: all, including drafts"))
        if self.journal_ids and self.report_type not in AS_OF_REPORTS:
            labels.append(self.env._("Journals: %s", ", ".join(self.journal_ids.mapped('name'))))
        if self.account_ids and self.report_type in ('trial_balance', 'general_ledger', 'cash_book', 'bank_book'):
            labels.append(self.env._("Account heads: %s", ", ".join(f"{a.code} {a.name}" for a in self.account_ids)))
        if self.report_type == 'general_ledger' and self.party_type != 'all':
            labels.append(self.env._("Party type: %s", dict(self._selection_party_type())[self.party_type]))
        if self.partner_ids and self.report_type in PARTY_FILTER_REPORTS:
            labels.append(self.env._("Parties: %s", ", ".join(self.partner_ids.mapped('display_name'))))
        return labels

    def _period_label(self):
        bs_to = bs_calendar.format_bs(self.date_to)
        if self.report_type in AS_OF_REPORTS:
            return self.env._("As of %(bs)s BS (%(ad)s)", bs=bs_to, ad=format_date(self.env, self.date_to))
        label = self.env._(
            "%(bs_from)s to %(bs_to)s BS (%(ad_from)s to %(ad_to)s)",
            bs_from=bs_calendar.format_bs(self.date_from), bs_to=bs_to,
            ad_from=format_date(self.env, self.date_from), ad_to=format_date(self.env, self.date_to),
        )
        if self.period_type == 'fiscal_year':
            return f"FY {bs_calendar.fiscal_year_label(int(self.fiscal_year))}: {label}"
        return label

    def _fiscal_year_start(self, date):
        return bs_calendar.fiscal_year_range(bs_calendar.fiscal_year_of(date))[0]

    def _line_domain(self, date_from=None, date_to=None):
        domain = [
            ('company_id', '=', self.company_id.id),
            ('display_type', 'not in', ('line_section', 'line_subsection', 'line_note')),
            ('parent_state', 'in', ('posted',) if self.target_move == 'posted' else ('posted', 'draft')),
        ]
        if date_from:
            domain.append(('date', '>=', date_from))
        if date_to:
            domain.append(('date', '<=', date_to))
        if self.journal_ids:
            domain.append(('journal_id', 'in', self.journal_ids.ids))
        return domain

    def _balances(self, domain):
        """{account: (debit, credit, balance)} of the journal items matching `domain`."""
        groups = self.env['account.move.line']._read_group(
            domain, ['account_id'], ['debit:sum', 'credit:sum', 'balance:sum'],
        )
        return {account: (debit, credit, balance) for account, debit, credit, balance in groups}

    def _round(self, amount):
        return self.currency_id.round(amount) + 0.0

    @staticmethod
    def _split(balance):
        return (balance, 0.0) if balance > 0 else (0.0, -balance)

    def _date_cells(self, date):
        return [bs_calendar.format_bs(date), fields.Date.to_string(date)]

    # Trial Balance -----------------------------------------------------------

    def _report_trial_balance(self):
        fy_start = self._fiscal_year_start(self.date_from)
        opening = defaultdict(float)
        for account, (_debit, _credit, balance) in self._balances(
            self._line_domain(date_to=self.date_from - timedelta(days=1))
            + [('account_id.internal_group', 'in', BALANCE_SHEET_GROUPS)],
        ).items():
            opening[account] += balance
        for account, (_debit, _credit, balance) in self._balances(
            self._line_domain(date_from=fy_start, date_to=self.date_from - timedelta(days=1))
            + [('account_id.internal_group', 'in', PROFIT_LOSS_GROUPS)],
        ).items():
            opening[account] += balance
        # Results of previous fiscal years are not closed by an entry: show them on the
        # undistributed profits account, as the balance sheet does.
        previous_results = sum(
            balance for _debit, _credit, balance in self._balances(
                self._line_domain(date_to=fy_start - timedelta(days=1))
                + [('account_id.internal_group', 'in', PROFIT_LOSS_GROUPS)],
            ).values()
        )
        if previous_results:
            opening[self.company_id.get_unaffected_earnings_account()] += previous_results
        period = self._balances(self._line_domain(self.date_from, self.date_to))

        accounts = (self.env['account.account'].browse([a.id for a in opening]) | self.env['account.account'].browse([a.id for a in period]))
        if self.show_zero_balance:
            accounts |= self.env['account.account'].search(self.env['account.account']._check_company_domain(self.company_id))
        if self.account_ids:
            accounts &= self.account_ids
        rows, totals = [], [0.0] * 6
        for account in accounts.sorted(lambda a: (a.code or '', a.id)):
            if account.internal_group == 'off':
                continue
            debit, credit, _balance = period.get(account, (0.0, 0.0, 0.0))
            open_balance = opening.get(account, 0.0)
            amounts = [*self._split(open_balance), debit, credit, *self._split(open_balance + debit - credit)]
            amounts = [self._round(amount) for amount in amounts]
            if not self.show_zero_balance and not any(amounts):
                continue
            totals = [total + amount for total, amount in zip(totals, amounts)]
            rows.append(_row([account.code, account.name, *amounts]))
        rows.append(_row([None, self.env._("Total"), *[self._round(total) for total in totals]], 'total'))
        notes = []
        if self._round(totals[4] - totals[5]):
            notes.append(self.env._("The closing debits and credits differ by %s.", self._round(totals[4] - totals[5])))
        return {
            'columns': [
                _text(self.env._("Code")), _text(self.env._("Account")),
                _amount(self.env._("Opening Dr")), _amount(self.env._("Opening Cr")),
                _amount(self.env._("Debit")), _amount(self.env._("Credit")),
                _amount(self.env._("Closing Dr")), _amount(self.env._("Closing Cr")),
            ],
            'rows': rows,
            'notes': notes,
        }

    # Profit and Loss ---------------------------------------------------------

    def _report_profit_loss(self):
        balances = self._balances(
            self._line_domain(self.date_from, self.date_to) + [('account_id.internal_group', 'in', PROFIT_LOSS_GROUPS)],
        )
        by_type = defaultdict(list)
        for account, (_debit, _credit, balance) in balances.items():
            by_type[account.account_type].append((account, balance))
        rows = []

        def section(title, account_types, sign):
            lines = sorted(
                (item for account_type in account_types for item in by_type[account_type]),
                key=lambda item: item[0].code or '',
            )
            total = self._round(sum(sign * balance for _account, balance in lines))
            rows.append(_row([title, None], 'header'))
            for account, balance in lines:
                rows.append(_row([f"{account.code} {account.name}", self._round(sign * balance)], level=1))
            rows.append(_row([self.env._("Total %s", title), total], 'subtotal'))
            return total

        revenue = section(self.env._("Revenue"), ['income'], -1)
        cost = section(self.env._("Cost of Sales"), ['expense_direct_cost'], 1)
        gross = self._round(revenue - cost)
        rows.append(_row([self.env._("Gross Profit"), gross], 'total'))
        other_income = section(self.env._("Other Income"), ['income_other'], -1)
        expenses = section(self.env._("Operating Expenses"), ['expense'], 1)
        depreciation = section(self.env._("Depreciation"), ['expense_depreciation'], 1)
        finance = section(self.env._("Finance Costs and Other Expenses"), ['expense_other'], 1)
        net = self._round(gross + other_income - expenses - depreciation - finance)
        rows.append(_row([self.env._("Net Profit (Loss) for the Period"), net], 'total'))
        return {'columns': [_text(self.env._("Particulars")), _amount(self.env._("Amount"))], 'rows': rows}

    # Balance Sheet -----------------------------------------------------------

    def _report_balance_sheet(self):
        fy_start = self._fiscal_year_start(self.date_to)
        balances = self._balances(self._line_domain(date_to=self.date_to))
        by_type = defaultdict(list)
        for account, (_debit, _credit, balance) in balances.items():
            by_type[account.account_type].append((account, balance))
        result_before = sum(
            balance for account, (_d, _c, balance) in self._balances(
                self._line_domain(date_to=fy_start - timedelta(days=1)) + [('account_id.internal_group', 'in', PROFIT_LOSS_GROUPS)],
            ).items()
        )
        result_year = sum(
            balance for account, (_d, _c, balance) in self._balances(
                self._line_domain(date_from=fy_start, date_to=self.date_to) + [('account_id.internal_group', 'in', PROFIT_LOSS_GROUPS)],
            ).items()
        )
        rows = []

        def lines(account_types, sign, level=1):
            items = sorted(
                (item for account_type in account_types for item in by_type[account_type]),
                key=lambda item: item[0].code or '',
            )
            for account, balance in items:
                if self._round(balance):
                    rows.append(_row([f"{account.code} {account.name}", self._round(sign * balance)], level=level))
            return self._round(sum(sign * balance for _account, balance in items))

        def group(title, parts, sign):
            rows.append(_row([title, None], 'header'))
            total = 0.0
            for part_title, account_types in parts:
                rows.append(_row([part_title, None], 'header', level=1))
                subtotal = lines(account_types, sign, level=2)
                rows.append(_row([self.env._("Total %s", part_title), subtotal], 'subtotal', level=1))
                total += subtotal
            return self._round(total)

        assets = group(self.env._("Assets"), [
            (self.env._("Non-current Assets"), ['asset_fixed', 'asset_non_current']),
            (self.env._("Current Assets"), ['asset_receivable', 'asset_cash', 'asset_current', 'asset_prepayments']),
        ], 1)
        rows.append(_row([self.env._("Total Assets"), assets], 'total'))
        liabilities = group(self.env._("Liabilities"), [
            (self.env._("Non-current Liabilities"), ['liability_non_current']),
            (self.env._("Current Liabilities"), ['liability_payable', 'liability_credit_card', 'liability_current']),
        ], -1)
        rows.append(_row([self.env._("Equity"), None], 'header'))
        equity = lines(['equity', 'equity_retained'], -1)
        unaffected = sum(balance for _account, balance in by_type['equity_unaffected'])
        retained = self._round(-(result_before + unaffected))
        profit = self._round(-result_year)
        rows.append(_row([self.env._("Retained Earnings of Previous Years"), retained], level=1))
        rows.append(_row([self.env._("Profit (Loss) for the Current Year"), profit], level=1))
        total_equity = self._round(equity + retained + profit)
        rows.append(_row([self.env._("Total Equity"), total_equity], 'subtotal'))
        rows.append(_row([self.env._("Total Equity and Liabilities"), self._round(liabilities + total_equity)], 'total'))
        notes = []
        if self._round(assets - liabilities - total_equity):
            notes.append(self.env._(
                "Assets differ from equity and liabilities by %s.", self._round(assets - liabilities - total_equity),
            ))
        return {'columns': [_text(self.env._("Particulars")), _amount(self.env._("Amount"))], 'rows': rows, 'notes': notes}

    # Ledgers -----------------------------------------------------------------

    def _ledger(self, accounts, include_all_history, debit_label, credit_label, extra_domain=None):
        """Opening balance, movements and closing balance of each account."""
        extra_domain = extra_domain or []
        MoveLine = self.env['account.move.line']
        fy_start = self._fiscal_year_start(self.date_from)
        domain = self._line_domain(self.date_from, self.date_to) + extra_domain
        if accounts is not None:
            domain.append(('account_id', 'in', accounts.ids))
        lines_by_account = MoveLine.search(domain, order='date, move_name, id').grouped('account_id')
        opening_domain = self._line_domain(date_to=self.date_from - timedelta(days=1)) + extra_domain
        if accounts is not None:
            opening_domain.append(('account_id', 'in', accounts.ids))
        openings = {}
        for account, (_d, _c, balance) in self._balances(opening_domain).items():
            if include_all_history or account.internal_group in BALANCE_SHEET_GROUPS:
                openings[account] = balance
        if not include_all_history:
            for account, (_d, _c, balance) in self._balances(
                self._line_domain(date_from=fy_start, date_to=self.date_from - timedelta(days=1))
                + extra_domain + [('account_id.internal_group', 'in', PROFIT_LOSS_GROUPS)]
                + ([('account_id', 'in', accounts.ids)] if accounts is not None else []),
            ).items():
                openings[account] = balance
        all_accounts = MoveLine.account_id.browse(list({*[a.id for a in openings], *[a.id for a in lines_by_account]}))
        rows = []
        for account in all_accounts.sorted(lambda a: (a.code or '', a.id)):
            balance = self._round(openings.get(account, 0.0))
            account_lines = lines_by_account.get(account, MoveLine)
            if not balance and not account_lines:
                continue
            rows.append(_row([f"{account.code} {account.name}", *[None] * 8], 'header'))
            rows.append(_row([None, None, None, None, None, self.env._("Opening Balance"), None, None, balance], 'subtotal', 1))
            total_debit = total_credit = 0.0
            for line in account_lines:
                balance = self._round(balance + line.balance)
                total_debit += line.debit
                total_credit += line.credit
                rows.append(_row([
                    *self._date_cells(line.date), line.move_name, line.journal_id.code, line.partner_id.name or '',
                    line.name or line.ref or '', self._round(line.debit), self._round(line.credit), balance,
                ], level=1))
            rows.append(_row([
                None, None, None, None, None, self.env._("Closing Balance"),
                self._round(total_debit), self._round(total_credit), balance,
            ], 'total', 1))
        return {
            'columns': [
                _text(self.env._("Date (BS)")), _text(self.env._("Date (AD)")), _text(self.env._("Entry")),
                _text(self.env._("Journal")), _text(self.env._("Partner")), _text(self.env._("Particulars")),
                _amount(debit_label), _amount(credit_label), _amount(self.env._("Balance")),
            ],
            'rows': rows,
        }

    def _party_domain(self):
        """Journal items of the selected parties (with their contacts) and party type."""
        domain = []
        if self.partner_ids:
            domain.append(('partner_id', 'child_of', self.partner_ids.ids))
        if self.party_type == 'customer':
            domain.append(('partner_id.customer_rank', '>', 0))
        elif self.party_type == 'supplier':
            domain.append(('partner_id.supplier_rank', '>', 0))
        elif self.party_type == 'employee':
            domain.append(('partner_id', 'in', self._get_employee_partners().ids))
        return domain

    def _report_general_ledger(self):
        return self._ledger(
            self.account_ids or None, False, self.env._("Debit"), self.env._("Credit"),
            extra_domain=self._party_domain(),
        )

    def _liquidity_accounts(self, journal_type):
        journals = self.env['account.journal'].search([
            ('company_id', '=', self.company_id.id), ('type', '=', journal_type),
        ])
        # Registered payments wait on the outstanding accounts of the payment methods until they
        # are matched with a bank statement line: count them, the matching then moves them to
        # the journal's account without changing the total.
        accounts = (
            journals.default_account_id
            | journals.inbound_payment_method_line_ids.payment_account_id
            | journals.outbound_payment_method_line_ids.payment_account_id
        )
        if self.account_ids:
            accounts &= self.account_ids
        return accounts

    def _report_cash_book(self):
        return self._ledger(self._liquidity_accounts('cash'), True, self.env._("Receipts"), self.env._("Payments"))

    def _report_bank_book(self):
        return self._ledger(self._liquidity_accounts('bank'), True, self.env._("Deposits"), self.env._("Withdrawals"))

    def _partner_account_types(self):
        return {
            'customer': ['asset_receivable'],
            'supplier': ['liability_payable'],
            'both': ['asset_receivable', 'liability_payable'],
        }[self.partner_type]

    def _report_partner_ledger(self):
        MoveLine = self.env['account.move.line']
        domain = [('account_id.account_type', 'in', self._partner_account_types()), ('partner_id', '!=', False)]
        if self.partner_ids:
            domain.append(('partner_id', 'in', self.partner_ids.ids))
        openings = dict(MoveLine._read_group(
            self._line_domain(date_to=self.date_from - timedelta(days=1)) + domain, ['partner_id'], ['balance:sum'],
        ))
        lines_by_partner = MoveLine.search(
            self._line_domain(self.date_from, self.date_to) + domain, order='date, move_name, id',
        ).grouped('partner_id')
        partners = self.env['res.partner'].browse(list({*[p.id for p in openings], *[p.id for p in lines_by_partner]}))
        rows = []
        for partner in partners.sorted(lambda p: (p.name or '', p.id)):
            balance = self._round(openings.get(partner, 0.0))
            partner_lines = lines_by_partner.get(partner, MoveLine)
            if not balance and not partner_lines:
                continue
            pan = f" (PAN {partner.vat})" if partner.vat else ''
            rows.append(_row([f"{partner.name}{pan}", *[None] * 8], 'header'))
            rows.append(_row([None, None, None, None, None, self.env._("Opening Balance"), None, None, balance], 'subtotal', 1))
            total_debit = total_credit = 0.0
            for line in partner_lines:
                balance = self._round(balance + line.balance)
                total_debit += line.debit
                total_credit += line.credit
                rows.append(_row([
                    *self._date_cells(line.date), line.move_name, line.account_id.code,
                    bs_calendar.format_bs(line.date_maturity) if line.date_maturity else '',
                    line.name or line.ref or '', self._round(line.debit), self._round(line.credit), balance,
                ], level=1))
            rows.append(_row([
                None, None, None, None, None, self.env._("Closing Balance"),
                self._round(total_debit), self._round(total_credit), balance,
            ], 'total', 1))
        return {
            'columns': [
                _text(self.env._("Date (BS)")), _text(self.env._("Date (AD)")), _text(self.env._("Entry")),
                _text(self.env._("Account")), _text(self.env._("Due (BS)")), _text(self.env._("Particulars")),
                _amount(self.env._("Debit")), _amount(self.env._("Credit")), _amount(self.env._("Balance")),
            ],
            'rows': rows,
        }

    # Day Book ----------------------------------------------------------------

    def _report_day_book(self):
        lines = self.env['account.move.line'].search(
            self._line_domain(self.date_from, self.date_to), order='date, move_name, move_id, id',
        )
        rows = []
        grand_debit = grand_credit = 0.0
        for date, day_lines in lines.grouped('date').items():
            rows.append(_row([f"{bs_calendar.format_bs(date)} BS ({fields.Date.to_string(date)})", *[None] * 6], 'header'))
            day_debit = day_credit = 0.0
            for move, move_lines in day_lines.grouped('move_id').items():
                first = True
                for line in move_lines:
                    rows.append(_row([
                        move.name if first else '', move.journal_id.code if first else '',
                        f"{line.account_id.code} {line.account_id.name}", line.partner_id.name or '',
                        line.name or move.ref or '', self._round(line.debit), self._round(line.credit),
                    ], level=1))
                    first = False
                    day_debit += line.debit
                    day_credit += line.credit
            rows.append(_row([None, None, None, None, self.env._("Total of the Day"), self._round(day_debit), self._round(day_credit)], 'subtotal', 1))
            grand_debit += day_debit
            grand_credit += day_credit
        rows.append(_row([None, None, None, None, self.env._("Total"), self._round(grand_debit), self._round(grand_credit)], 'total'))
        return {
            'columns': [
                _text(self.env._("Entry")), _text(self.env._("Journal")), _text(self.env._("Account")),
                _text(self.env._("Partner")), _text(self.env._("Particulars")),
                _amount(self.env._("Debit")), _amount(self.env._("Credit")),
            ],
            'rows': rows,
        }

    # Aged balances -----------------------------------------------------------

    def _report_aged_receivable(self):
        return self._aged_balance('asset_receivable', 1)

    def _report_aged_payable(self):
        return self._aged_balance('liability_payable', -1)

    def _aged_balance(self, account_type, sign):
        """Amounts still open at the end date, by how many days they are overdue."""
        domain = self._line_domain(date_to=self.date_to) + [('account_id.account_type', '=', account_type)]
        if self.partner_ids:
            domain.append(('partner_id', 'in', self.partner_ids.ids))
        totals_by_partner = defaultdict(lambda: [0.0] * len(AGING_BUCKETS))
        for line in self.env['account.move.line'].search(domain):
            # Only the reconciliations made by the end date count
            matched = sum(
                partial.amount for partial in line.matched_credit_ids if partial.max_date <= self.date_to
            ) - sum(
                partial.amount for partial in line.matched_debit_ids if partial.max_date <= self.date_to
            )
            open_amount = self._round(line.balance - matched)
            if not open_amount:
                continue
            overdue = (self.date_to - (line.date_maturity or line.date)).days
            for index, (low, high, _label) in enumerate(AGING_BUCKETS):
                if (low is None or overdue >= low) and (high is None or overdue <= high):
                    totals_by_partner[line.partner_id][index] += sign * open_amount
                    break
        rows, grand = [], [0.0] * len(AGING_BUCKETS)
        for partner in sorted(totals_by_partner, key=lambda p: (p.name or '', p.id)):
            amounts = [self._round(amount) for amount in totals_by_partner[partner]]
            if not any(amounts):
                continue
            grand = [total + amount for total, amount in zip(grand, amounts)]
            rows.append(_row([partner.name or self.env._("Unknown Partner"), partner.vat or '', *amounts, self._round(sum(amounts))]))
        rows.append(_row([self.env._("Total"), None, *[self._round(total) for total in grand], self._round(sum(grand))], 'total'))
        return {
            'columns': [
                _text(self.env._("Partner")), _text(self.env._("PAN")),
                *[_amount(label) for _low, _high, label in AGING_BUCKETS], _amount(self.env._("Total")),
            ],
            'rows': rows,
        }

    # VAT ---------------------------------------------------------------------

    def _tax_kind(self, tax):
        """'taxable', 'export', 'import' or 'exempt', from the Nepal taxes or their amounts."""
        xmlid = tax.get_external_id().get(tax.id, '')
        if xmlid.endswith('_tax_sale_export') or tax.tax_group_id.get_external_id().get(tax.tax_group_id.id, '').endswith('tax_group_zero_rated'):
            return 'export'
        if tax.amount_type == 'percent' and tax.amount > 0:
            return 'import' if xmlid.endswith('_tax_purchase_import_vat_13') else 'taxable'
        return 'exempt'

    def _vat_moves(self, move_types):
        domain = [
            ('company_id', '=', self.company_id.id),
            ('move_type', 'in', move_types),
            ('state', '=', 'posted') if self.target_move == 'posted' else ('state', 'in', ('posted', 'draft')),
            ('invoice_date', '>=', self.date_from),
            ('invoice_date', '<=', self.date_to),
        ]
        if self.journal_ids:
            domain.append(('journal_id', 'in', self.journal_ids.ids))
        if self.partner_ids:
            domain.append(('partner_id', 'in', self.partner_ids.ids))
        return self.env['account.move'].search(domain, order='invoice_date, name, id')

    def _vat_amounts(self, move, sign):
        amounts = defaultdict(float)
        kinds = {}
        for line in move.invoice_line_ids.filtered(lambda line: line.display_type == 'product'):
            taxes = line.tax_ids.filtered(lambda tax: not tax.is_withholding_tax)
            line_kinds = {kinds.setdefault(tax, self._tax_kind(tax)) for tax in taxes} or {'exempt'}
            kind = next((k for k in ('import', 'taxable', 'export') if k in line_kinds), 'exempt')
            amounts[kind] += sign * line.balance
        for line in move.line_ids.filtered(lambda line: line.tax_line_id and not line.tax_line_id.is_withholding_tax):
            key = 'import_vat' if self._tax_kind(line.tax_line_id) == 'import' else 'vat'
            amounts[key] += sign * line.balance
        return amounts

    def _report_vat_sales(self):
        rows, totals = [], [0.0] * 5
        for move in self._vat_moves(('out_invoice', 'out_refund')):
            amounts = self._vat_amounts(move, -1)
            values = [amounts['exempt'], amounts['export'], amounts['taxable'], amounts['vat']]
            values = [self._round(sum(values)), *[self._round(value) for value in values]]
            totals = [total + value for total, value in zip(totals, values)]
            rows.append(_row([
                bs_calendar.format_bs(move.invoice_date), move.name, move.partner_id.name or '',
                move.partner_id.vat or '', *values,
            ]))
        rows.append(_row([None, None, self.env._("Total"), None, *[self._round(total) for total in totals]], 'total'))
        return {
            'columns': [
                _text(self.env._("Date (BS)")), _text(self.env._("Invoice No.")), _text(self.env._("Buyer's Name")),
                _text(self.env._("Buyer's PAN")), _amount(self.env._("Total Sales")),
                _amount(self.env._("Non-taxable Sales")), _amount(self.env._("Export Sales")),
                _amount(self.env._("Taxable Amount")), _amount(self.env._("VAT")),
            ],
            'rows': rows,
        }

    def _report_vat_purchase(self):
        rows, totals = [], [0.0] * 6
        for move in self._vat_moves(('in_invoice', 'in_refund')):
            amounts = self._vat_amounts(move, 1)
            values = [amounts['exempt'], amounts['taxable'], amounts['vat'], amounts['import'], amounts['import_vat']]
            values = [self._round(sum(values)), *[self._round(value) for value in values]]
            totals = [total + value for total, value in zip(totals, values)]
            rows.append(_row([
                bs_calendar.format_bs(move.invoice_date), move.ref or move.name, move.partner_id.name or '',
                move.partner_id.vat or '', *values,
            ]))
        rows.append(_row([None, None, self.env._("Total"), None, *[self._round(total) for total in totals]], 'total'))
        return {
            'columns': [
                _text(self.env._("Date (BS)")), _text(self.env._("Bill No.")), _text(self.env._("Supplier's Name")),
                _text(self.env._("Supplier's PAN")), _amount(self.env._("Total Purchase")),
                _amount(self.env._("Non-taxable Purchase")), _amount(self.env._("Taxable Purchase")),
                _amount(self.env._("Input VAT")), _amount(self.env._("Taxable Import")), _amount(self.env._("Import VAT")),
            ],
            'rows': rows,
        }

    def _report_vat_summary(self):
        lines = self.env['account.move.line'].search(
            self._line_domain(self.date_from, self.date_to)
            + [('tax_line_id', '!=', False), ('tax_line_id.is_withholding_tax', '=', False)],
        )
        by_month = defaultdict(lambda: [0.0, 0.0])
        for line in lines:
            year, month, _day = bs_calendar.to_bs(line.date)
            if line.tax_line_id.type_tax_use == 'sale':
                by_month[year, month][0] -= line.balance
            else:
                by_month[year, month][1] += line.balance
        rows, total_output, total_input = [], 0.0, 0.0
        for (year, month), (output_vat, input_vat) in sorted(by_month.items()):
            total_output += output_vat
            total_input += input_vat
            rows.append(_row([
                f"{bs_calendar.MONTH_NAMES[month - 1]} {year}",
                self._round(output_vat), self._round(input_vat), self._round(output_vat - input_vat),
            ]))
        net = self._round(total_output - total_input)
        rows.append(_row([self.env._("Total"), self._round(total_output), self._round(total_input), net], 'total'))
        notes = [
            self.env._("VAT payable for the period: %s", net) if net >= 0
            else self.env._("VAT refundable (credit carried forward): %s", -net),
        ]
        return {
            'columns': [
                _text(self.env._("Month (BS)")), _amount(self.env._("Output VAT (Sales)")),
                _amount(self.env._("Input VAT (Purchases)")), _amount(self.env._("Net VAT")),
            ],
            'rows': rows,
            'notes': notes,
        }

    # TDS ---------------------------------------------------------------------

    def _report_tds(self):
        lines = self.env['account.move.line'].search(
            self._line_domain(self.date_from, self.date_to) + [('tax_line_id.is_withholding_tax', '=', True)],
            order='date, move_name, id',
        )
        if self.partner_ids:
            lines = lines.filtered(lambda line: line.partner_id in self.partner_ids)
        rows = []
        sections = [
            ('purchase', self.env._("TDS Deducted from Payments (Payable)")),
            ('sale', self.env._("TDS Deducted by Customers (Receivable)")),
        ]
        for type_tax_use, title in sections:
            section_lines = lines.filtered(lambda line: line.tax_line_id.type_tax_use == type_tax_use)
            if not section_lines:
                continue
            rows.append(_row([title, *[None] * 6], 'header'))
            base_total = tds_total = 0.0
            for line in section_lines:
                base, tds = self._round(abs(line.tax_base_amount)), self._round(abs(line.balance))
                base_total += base
                tds_total += tds
                rows.append(_row([
                    bs_calendar.format_bs(line.date), line.move_name, line.partner_id.name or '',
                    line.partner_id.vat or '', line.tax_line_id.name, base, tds,
                ], level=1))
            rows.append(_row([None, None, None, None, self.env._("Total"), self._round(base_total), self._round(tds_total)], 'total', 1))
        return {
            'columns': [
                _text(self.env._("Date (BS)")), _text(self.env._("Entry")), _text(self.env._("Partner")),
                _text(self.env._("PAN")), _text(self.env._("TDS Type")),
                _amount(self.env._("Taxable Amount")), _amount(self.env._("TDS Amount")),
            ],
            'rows': rows,
        }
