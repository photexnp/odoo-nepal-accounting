import io

import xlsxwriter

from odoo.http import Controller, request, route
from odoo.http.stream import content_disposition

XLSX_MIMETYPE = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
NAVY, BLUE, CRIMSON = '#0B2A5B', '#003893', '#DC143C'
BAND, LIGHT, BORDER, MUTED = '#EEF3FB', '#E6EDF8', '#C9D6EA', '#6B7280'
TONES = {'primary': BLUE, 'positive': '#15803D', 'negative': '#B91C1C', 'neutral': '#111827'}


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
        columns = data['columns']
        last_col = max(len(columns) - 1, 3)
        digits = '0.' + '0' * decimal_places if decimal_places else '0'
        # Accounting style: negatives in red parentheses, zero as a dash
        amount_format = f'#,##{digits};[Red](#,##{digits});"-"'
        cache = {}

        def fmt(**props):
            key = tuple(sorted(props.items()))
            if key not in cache:
                cache[key] = workbook.add_format({'font_name': 'Calibri', 'font_size': 10, 'valign': 'vcenter', **props})
            return cache[key]

        # Header block -----------------------------------------------------------
        sheet.set_row(0, 30)
        sheet.merge_range(0, 0, 0, last_col, data['title'], fmt(bold=True, font_size=16, font_color='#FFFFFF', bg_color=NAVY, indent=1))
        sheet.merge_range(1, 0, 1, last_col, data['category_label'].upper(), fmt(bold=True, font_size=9, font_color=CRIMSON, indent=1, bottom=2, bottom_color=CRIMSON))
        company = data['company']
        company_line = f"{company.name}   |   PAN {company.vat}" if company.vat else company.name
        sheet.merge_range(2, 0, 2, last_col, company_line, fmt(bold=True, font_size=11, font_color=NAVY, indent=1))
        sheet.merge_range(3, 0, 3, last_col, data['period'], fmt(font_color='#374151', indent=1))
        row = 4
        if data['filters']:
            sheet.merge_range(row, 0, row, last_col, "Filters: " + "   ·   ".join(data['filters']), fmt(italic=True, font_color=MUTED, indent=1))
            row += 1

        # Summary cards: label over value, side by side ------------------------
        if data['summary']:
            row += 1
            for index, card in enumerate(data['summary']):
                col = index * 2 if len(columns) >= 2 * len(data['summary']) else index
                span_end = min(col + (1 if len(columns) >= 2 * len(data['summary']) else 0), last_col)
                label_format = fmt(bold=True, font_size=8, font_color=MUTED, bg_color='#F5F8FD', top=5, top_color=TONES[card['tone']], indent=1)
                value_format = fmt(bold=True, font_size=13, font_color=TONES[card['tone']], bg_color='#F5F8FD', indent=1,
                                   num_format='#,##0' if card['count'] else amount_format, align='left')
                if span_end > col:
                    sheet.merge_range(row, col, row, span_end, card['label'].upper(), label_format)
                    sheet.merge_range(row + 1, col, row + 1, span_end, card['value'], value_format)
                else:
                    sheet.write(row, col, card['label'].upper(), label_format)
                    sheet.write_number(row + 1, col, card['value'], value_format)
            sheet.set_row(row + 1, 22)
            row += 2
        if data['status']:
            ok = data['status']['ok']
            row += 1
            sheet.merge_range(row, 0, row, last_col, ("✓ " if ok else "! ") + data['status']['label'], fmt(
                bold=True, font_color='#166534' if ok else '#991B1B', bg_color='#ECFDF3' if ok else '#FEF2F2', indent=1,
            ))
            row += 1

        # Table ------------------------------------------------------------------
        header_row = row + 1
        sheet.set_row(header_row, 22)
        for index, column in enumerate(columns):
            sheet.write(header_row, index, column['label'].upper(), fmt(
                bold=True, font_size=9, font_color='#FFFFFF', bg_color=NAVY, text_wrap=True,
                align='right' if column['type'] == 'amount' else 'left',
            ))
        widths = [len(column['label']) + 2 for column in columns]
        styles = {
            'line': {'bottom': 1, 'bottom_color': '#E5EAF2'},
            'header': {'bold': True, 'font_color': NAVY, 'bg_color': BAND, 'bottom': 1, 'bottom_color': BORDER},
            'subtotal': {'bold': True, 'bg_color': '#FBFCFE', 'top': 1, 'top_color': BORDER, 'bottom': 1, 'bottom_color': BORDER},
            'total': {'bold': True, 'font_color': NAVY, 'bg_color': LIGHT, 'top': 2, 'top_color': BLUE, 'bottom': 6, 'bottom_color': BLUE},
        }
        for offset, report_row in enumerate(data['rows'], start=1):
            excel_row = header_row + offset
            style = styles[report_row['style']]
            for index, cell in enumerate(report_row['cells']):
                is_amount = columns[index]['type'] == 'amount'
                props = dict(style)
                if index == 0 and report_row['style'] == 'header':
                    props.update(left=5, left_color=BLUE)
                if is_amount:
                    props['num_format'] = amount_format
                elif index == 0 and report_row['level']:
                    props['indent'] = report_row['level']
                cell_format = fmt(**props)
                if cell is None:
                    sheet.write_blank(excel_row, index, None, cell_format)
                elif is_amount:
                    sheet.write_number(excel_row, index, cell, cell_format)
                else:
                    sheet.write_string(excel_row, index, str(cell), cell_format)
                    width = len(str(cell)) + 2 * (report_row['level'] if index == 0 else 0)
                    if not (report_row['style'] == 'header' and index == 0):
                        widths[index] = max(widths[index], width)
        last_row = header_row + len(data['rows'])
        if not data['rows']:
            sheet.merge_range(header_row + 1, 0, header_row + 1, last_col, "No entries for this period and these filters.",
                              fmt(italic=True, font_color=MUTED, align='center'))
            last_row += 1

        # Notes, signatures, print setup ---------------------------------------
        note_row = last_row + 2
        for offset, note in enumerate(data['notes']):
            sheet.merge_range(note_row + offset, 0, note_row + offset, last_col, note, fmt(bold=True, bg_color='#FFF7F8', left=5, left_color=CRIMSON, indent=1))
        if data['signatures']:
            sign_row = note_row + len(data['notes']) + 3
            labels = [("Prepared by", "Accountant"), ("Checked by", "Finance Manager"), ("Approved by", "Director / Proprietor")]
            span = max((last_col + 1) // 3, 1)
            for index, (label, hint) in enumerate(labels):
                first = index * span
                last = min(first + span - 1, last_col) if index < 2 else last_col
                if first > last_col:
                    break
                if last > first:
                    sheet.merge_range(sign_row, first, sign_row, last, label, fmt(bold=True, top=1, align='center'))
                    sheet.merge_range(sign_row + 1, first, sign_row + 1, last, hint, fmt(font_color=MUTED, font_size=9, align='center'))
                else:
                    sheet.write(sign_row, first, label, fmt(bold=True, top=1, align='center'))
                    sheet.write(sign_row + 1, first, hint, fmt(font_color=MUTED, font_size=9, align='center'))
            note_row = sign_row + 2
        sheet.write(note_row + len(data['notes']) + 2, 0, data['printed'], fmt(italic=True, font_size=8, font_color='#9CA3AF'))

        for index, width in enumerate(widths):
            minimum = 14 if columns[index]['type'] == 'amount' else 9
            sheet.set_column(index, index, min(max(width + 1, minimum), 55))
        sheet.freeze_panes(header_row + 1, 0)
        sheet.hide_gridlines(2)
        sheet.set_landscape()
        sheet.set_paper(9)
        sheet.fit_to_pages(1, 0)
        sheet.repeat_rows(header_row)
        sheet.set_margins(left=0.4, right=0.4, top=0.5, bottom=0.6)
        sheet.set_footer(f"&L&8{company.name} · {data['title']}&R&8Page &P of &N")
        workbook.close()
        return output.getvalue()
