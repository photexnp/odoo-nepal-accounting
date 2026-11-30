{
    'name': "Accounting",
    'version': '20.0.1.1.1',
    'category': 'Accounting/Accounting',
    'summary': "Journal entries, Day Book and financial reports for Nepal, in Bikram Sambat",
    'description': """
Accounting for Nepali businesses on Odoo Community:
journal entries, Day Book, Trial Balance, Profit and Loss, Balance Sheet, General Ledger,
Cash Book, Bank Book, Partner Ledger, Aged Receivables and Payables, and the IRD VAT Sales
and Purchase Registers, VAT Summary and TDS reports, by Nepali fiscal year (Shrawan to Ashadh)
with Bikram Sambat dates. Each report can be viewed, printed as PDF or exported to Excel.
""",
    'author': "Subash Niraula",
    'website': "https://github.com/photexnp/odoo-nepal-accounting",
    'depends': ['account', 'l10n_np_nfrs'],
    'data': [
        'security/nepal_accounting_security.xml',
        'security/ir.access.csv',
        'report/np_accounting_reports.xml',
        'report/np_accounting_templates.xml',
        'views/np_accounting_report_views.xml',
        'views/nepal_accounting_menus.xml',
    ],
    'uninstall_hook': 'uninstall_hook',
    'images': ['static/description/banner.png'],
    'application': True,
    'license': 'LGPL-3',
    'price': 27,
    'currency': 'USD',
    'support': 'https://github.com/photexnp/odoo-nepal-accounting/issues',
    'buy_now_url': 'https://photexbot.com/downloads/nepal_accounting',
}
