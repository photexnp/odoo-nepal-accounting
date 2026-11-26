from odoo import models

from odoo.addons.account.models.chart_template import template


class AccountChartTemplate(models.AbstractModel):
    _inherit = 'account.chart.template'

    @template('np')
    def _get_np_template_data(self):
        return {
            'code_digits': '6',
        }

    @template('np', 'res.company')
    def _get_np_res_company(self):
        return {
            self.env.company.id: {
                'account_fiscal_country_id': 'base.np',
                'bank_account_code_prefix': '1101',
                'cash_account_code_prefix': '1102',
                'transfer_account_code_prefix': '1106',
                'transfer_account_id': 'l10n_np_110600',
                'account_default_pos_receivable_account_id': 'l10n_np_120200',
                'income_currency_exchange_account_id': 'l10n_np_420200',
                'expense_currency_exchange_account_id': 'l10n_np_521000',
                'account_journal_suspense_account_id': 'l10n_np_110300',
                'default_cash_difference_expense_account_id': 'l10n_np_521400',
                'default_cash_difference_income_account_id': 'l10n_np_420400',
                'account_journal_early_pay_discount_loss_account_id': 'l10n_np_521500',
                'account_journal_early_pay_discount_gain_account_id': 'l10n_np_420300',
                'account_sale_tax_id': 'l10n_np_tax_sale_vat_13',
                'account_purchase_tax_id': 'l10n_np_tax_purchase_vat_13',
                'deferred_expense_account_id': 'l10n_np_120700',
                'deferred_revenue_account_id': 'l10n_np_210300',
                'income_account_id': 'l10n_np_410100',
                'expense_account_id': 'l10n_np_510200',
                'receivable_account_id': 'l10n_np_120100',
                'payable_account_id': 'l10n_np_210100',
                'account_stock_valuation_id': 'l10n_np_130100',
                'withholding_tax_base_account_id': 'l10n_np_110700',
                # Nepal's fiscal year ends on the last day of Ashadh, around 16 July
                'fiscalyear_last_month': '7',
                'fiscalyear_last_day': 16,
            },
        }

    @template('np', 'account.journal')
    def _get_np_account_journal(self):
        return {
            'bank': {'default_account_id': 'l10n_np_110100'},
            'cash': {
                'name': self.env._("Cash"),
                'type': 'cash',
                'default_account_id': 'l10n_np_110200',
            },
        }

    @template('np', 'account.account')
    def _get_np_account_account(self):
        return {
            'l10n_np_130100': {'account_stock_variation_id': 'l10n_np_510500'},
        }
