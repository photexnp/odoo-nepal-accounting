import io

import xlsxwriter

from odoo.http import Controller, request, route
from odoo.http.stream import content_disposition

XLSX_MIMETYPE = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


class NpAccountingReportController(Controller):

    @route('/nepal_accounting/report/xlsx/<int:wizard_id>', type='http', auth='user', readonly=True)
    def report_xlsx(self, wizard_id):
        # Access rules only let users read their own report requests
        wizard = request.env['np.accounting.report'].browse(wizard_id).exists()
        if not wizard:
            raise request.not_found()
        wizard.check_access('read')
        data = wizard._get_report_data()
        content = self._write_workbook(data, wizard.currency_id.decimal_places)
        filename = f"{data['title']} - {wizard.date_to_bs}.xlsx"
        return request.make_response(content, headers=[
            ('Content-Type', XLSX_MIMETYPE),
            ('Content-Length', len(content)),
            ('Content-Disposition', content_disposition(filename)),
        ])

    def _write_workbook(self, data, decimal_places):
        output = io.BytesIO()
        workbook = xlsxwriter.Workbook(output, {'in_memory': True})
        sheet = workbook.add_worksheet(data['title'][:31])
        amount_format = '#,##0' + ('.' + '0' * decimal_places if decimal_places else '')
        styles = {}

        def style(kind, row_style, level=0):
            key = (kind, row_style, level)
            if key not in styles:
                props = {'valign': 'top'}
                if kind == 'amount':
                    props['num_format'] = amount_format
                elif level:
                    props['indent'] = level
                if row_style in ('header', 'subtotal', 'total'):
                    props['bold'] = True
                if row_style == 'header':
                    props['bg_color'] = '#F2F2F2'
                if row_style == 'total':
                    props['top'] = 1
                styles[key] = workbook.add_format(props)
            return styles[key]

        sheet.write(0, 0, data['title'], workbook.add_format({'bold': True, 'font_size': 14}))
        company = data['company']
        sheet.write(1, 0, f"{company.name}, PAN {company.vat}" if company.vat else company.name)
        sheet.write(2, 0, data['period'])
        if data['filters']:
            sheet.write(3, 0, '; '.join(data['filters']))
        header_format = workbook.add_format({'bold': True, 'bottom': 1})
        header_amount_format = workbook.add_format({'bold': True, 'bottom': 1, 'align': 'right'})
        columns = data['columns']
        widths = [len(column['label']) for column in columns]
        first_row = 4
        for index, column in enumerate(columns):
            sheet.write(first_row, index, column['label'], header_amount_format if column['type'] == 'amount' else header_format)
        for row_index, row in enumerate(data['rows'], start=first_row + 1):
            for index, cell in enumerate(row['cells']):
                kind = columns[index]['type']
                cell_format = style(kind, row['style'], row['level'] if index == 0 else 0)
                if cell is None:
                    sheet.write_blank(row_index, index, None, cell_format)
                elif kind == 'amount':
                    sheet.write_number(row_index, index, cell, cell_format)
                else:
                    sheet.write_string(row_index, index, str(cell), cell_format)
                    widths[index] = max(widths[index], len(str(cell)) + 2 * (row['level'] if index == 0 else 0))
            if row['style'] == 'header' and all(cell is None for cell in row['cells'][1:]):
                widths[0] = max(widths[0], 12)
        note_row = first_row + len(data['rows']) + 2
        for offset, note in enumerate(data['notes']):
            sheet.write(note_row + offset, 0, note, workbook.add_format({'bold': True}))
        for index, width in enumerate(widths):
            sheet.set_column(index, index, min(max(width + 2, 12 if columns[index]['type'] == 'amount' else 8), 60))
        sheet.freeze_panes(first_row + 1, 0)
        workbook.close()
        return output.getvalue()
