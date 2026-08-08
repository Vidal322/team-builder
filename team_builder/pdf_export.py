"""Renders the current teams to a PDF file."""

from __future__ import annotations

from html import escape

from PySide6.QtCore import QMarginsF, QSizeF
from PySide6.QtGui import QPageLayout, QPageSize, QTextDocument
from PySide6.QtPrintSupport import QPrinter

from .models import Team

COLUMNS = 2


def teams_to_html(teams: list[Team], nicknames: bool = False) -> str:
    """Two-column layout, mirroring the printable sheet the web version produced.
    Qt's rich-text engine has no CSS grid, so a table does the columns.

    `nicknames` follows the window's own setting, so the printed sheet reads the
    same way as the board it was exported from."""
    cells = []
    for team in teams:
        items = "".join(
            f"<li>{escape(p.display_name(nicknames))}</li>" for p in team.participants
        )
        cells.append(
            f'<td width="50%" valign="top">'
            f'<p><b>{escape(team.name)}</b>'
            f'<span style="color:#6b7280;"> ({len(team.participants)})</span></p>'
            f'<ul>{items or "<li>—</li>"}</ul>'
            f"</td>"
        )

    rows = []
    for i in range(0, len(cells), COLUMNS):
        row = cells[i : i + COLUMNS]
        row += ['<td width="50%"></td>'] * (COLUMNS - len(row))  # pad the last row
        rows.append("<tr>" + "".join(row) + "</tr>")

    return f"""<html>
      <body>
        <h1 style="font-size:18pt;">Equipas</h1>
        <table width="100%" cellspacing="12" cellpadding="4">{"".join(rows)}</table>
      </body>
    </html>"""


def export_teams_pdf(teams: list[Team], path: str, nicknames: bool = False) -> None:
    printer = QPrinter(QPrinter.PrinterMode.HighResolution)
    printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
    printer.setOutputFileName(path)
    printer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    printer.setPageMargins(QMarginsF(15, 15, 15, 15), QPageLayout.Unit.Millimeter)

    document = QTextDocument()
    document.setHtml(teams_to_html(teams, nicknames))
    page = printer.pageRect(QPrinter.Unit.Point)
    document.setPageSize(QSizeF(page.width(), page.height()))
    document.print_(printer)
