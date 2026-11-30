{
    'name': "Accounting (l10n_np_nfrs)",
    'version': '20.0.1.0.3',
    'icon': '/account/static/description/l10n.png',
    'countries': ['np'],
    'category': 'Accounting/Localizations/Account Charts',
    'summary': "Chart of accounts, VAT 13% and TDS for Nepal",
    'description': """
Nepal accounting localization
=============================
- Chart of accounts grouped for the NFRS financial statements
- VAT 13%, VAT-exempt and zero-rated (export) taxes on sales and purchases
- TDS (tax deducted at source) withholding taxes on payments
- Domestic and Export fiscal positions
- PAN as the tax identification number of partners
""",
    'author': "Subash Niraula",
    'website': "https://github.com/photexnp/odoo-nepal-accounting",
    'depends': [
        'account',
        'l10n_account_withholding_tax',
    ],
    'auto_install': ['account'],
    'data': [
        'data/res_country_data.xml',
    ],
    'demo': [
        'demo/demo_company.xml',
    ],
    'images': ['static/description/banner.png'],
    'license': 'LGPL-3',
    'price': 27,
    'currency': 'USD',
    'support': 'https://github.com/photexnp/odoo-nepal-accounting/issues',
    'buy_now_url': 'https://photexbot.com/downloads/l10n_np_nfrs',
}
