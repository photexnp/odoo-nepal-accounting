# Nepal Accounting for Odoo

Odoo 20.0 modules for Nepali businesses on Odoo Community:

| Module | What it adds |
| --- | --- |
| `nepal_accounting` | **Nepal Accounting** app: journal entries, Day Book and all financial reports, by Nepali fiscal year (Shrawan to Asar) with Bikram Sambat dates. View on screen, print as PDF, export to Excel. |
| `l10n_np_nfrs` | **Nepal Accounting - L10n_np_nfrs** localization: chart of accounts, VAT 13%, exempt, zero-rated and import VAT, TDS 1.5% / 10% / 15%, fiscal positions, PAN. |

![Trial Balance](nepal_accounting/static/description/screenshot_trial_balance.png)

## Reports

- **Financial statements:** Trial Balance, Profit and Loss, Balance Sheet
- **Books:** Day Book, General Ledger, Cash Book, Bank Book
- **Partners:** Partner Ledger, Aged Receivables, Aged Payables
- **Tax (IRD):** VAT Sales Register, VAT Purchase Register, VAT Summary, TDS Report

Each report is computed for a fiscal year, a BS month or custom dates, from posted (or all)
journal items, and filtered by journals, accounts and partners where it applies.

## Installation

1. Put both folders in a directory on your Odoo addons path.
2. Update the apps list, then install **Nepal Accounting** (it installs `l10n_np_nfrs`).
3. For a new Nepali company, choose the *Nepal* chart of accounts in the accounting settings.

Check the tax rates and accounts with your accountant before going live.

## Tests

```sh
odoo-bin -d <db> -i nepal_accounting --test-tags /nepal_accounting,/l10n_np_nfrs
```

## Data sources

BS month lengths come from the tables of
[bikram-sambat](https://github.com/medic/bikram-sambat) 1.8.1 (Apache-2.0) and
[nepali-date-converter](https://github.com/subeshb1/Nepali-Date) 3.4.2 (MIT), which agree on
every month of their common range, 2000 to 2090 BS.

## License

LGPL-3. See [LICENSE](LICENSE).
