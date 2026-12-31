"""Convierte informes Markdown en PDF livianos con fuentes Unicode incluidas en la aplicación."""

import html
import io
import re
import tempfile
import unicodedata
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

from fpdf import FPDF

FONT_DIR = Path(__file__).resolve().parents[1] / "assets" / "fonts"
FONTS = {
    "": "DejaVuSans.ttf",
    "B": "DejaVuSans-Bold.ttf",
    "I": "DejaVuSans-Oblique.ttf",
    "BI": "DejaVuSans-BoldOblique.ttf",
}
ACCENT = (20, 94, 105)
DARK = (31, 41, 55)
BODY = (51, 59, 70)
MUTED = (107, 114, 128)
RULE = (216, 223, 226)

HEADING = re.compile(r"^\s{0,3}(#{1,6})(?:\s+(.*)|$)")
LIST = re.compile(r"^(\s*)([-*+]|\d{1,4}[.)])\s+(.*)$")
HR = re.compile(r"^\s{0,3}(?:(?:-\s*){3,}|(?:\*\s*){3,}|(?:_\s*){3,})$")
FENCE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")
TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)*\|?\s*$")

INLINE = re.compile(
    r"\\(?P<escaped>[\\`*_{}\[\]()#+\-.!>|~<])"
    r"|`(?P<code>[^`]+)`"
    r"|\*\*\*(?P<bi>.+?)\*\*\*"
    r"|\*\*(?P<b>.+?)\*\*(?!\*)"
    r"|(?<!\w)__(?P<bu>.+?)__(?!\w)"
    r"|(?<!\*)\*(?P<i>[^*\n]+?)\*(?!\*)"
    r"|(?<!\w)_(?P<iu>[^_\n]+?)_(?!\w)"
    r"|~~(?P<s>.+?)~~"
)


@lru_cache(maxsize=1)
def _font_coverage():
    from fontTools.ttLib import TTFont

    coverage = []
    for name in FONTS.values():
        with TTFont(FONT_DIR / name, lazy=True) as font:
            coverage.append(frozenset(font.getBestCmap()))
    return frozenset.intersection(*coverage)


@lru_cache(maxsize=1)
def _cjk_font():
    """PyMuPDF ya es una dependencia e incluye una fuente para informes en chino."""
    try:
        import pymupdf
        from fontTools.ttLib import TTFont

        data = pymupdf.Font("cjk").buffer
        with TTFont(io.BytesIO(data), fontNumber=0, lazy=True) as font:
            return data, frozenset(font.getBestCmap())
    except Exception:
        return None, frozenset()


def _style(bold=False, italic=False):
    return ("B" if bold else "") + ("I" if italic else "")


def parse_inline(text, bold=False, italic=False):
    """Devuelve fragmentos (texto, estilo) sin marcas de Markdown."""
    text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\((?:[^()\s]|\([^()]*\))+(?:\s+\"[^\"]*\")?\)", r"\1", text)
    text = re.sub(r"<((?:https?://|mailto:)[^>]+)>", r"\1", text)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"</?(?:p|div|span|em|strong|b|i|u|s|del|code|sup|sub)\b[^>]*>", "", text, flags=re.I)

    out = []

    def plain(value):
        value = value.replace("**", "").replace("`", "")
        if value:
            out.append((html.unescape(value), _style(bold, italic)))

    pos = 0
    for m in INLINE.finditer(text):
        plain(text[pos:m.start()])
        kind = m.lastgroup
        value = m.group(kind)
        if kind in ("escaped", "code"):
            out.append((value, _style(bold, italic)))
        else:
            is_bold = kind in ("b", "bu", "bi")
            is_italic = kind in ("i", "iu", "bi")
            out.extend(parse_inline(value, bold or is_bold, italic or is_italic))
        pos = m.end()
    plain(text[pos:])
    return out


def _format_date(value):
    tz = ZoneInfo("America/Montevideo")
    if value:
        try:
            dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            if dt.tzinfo is not None:
                dt = dt.astimezone(tz)
            return dt.strftime("%d/%m/%Y")
        except (TypeError, ValueError):
            return str(value)
    return datetime.now(tz).strftime("%d/%m/%Y")


def _is_cjk(ch):
    o = ord(ch)
    return (0x2E80 <= o <= 0x9FFF or 0xAC00 <= o <= 0xD7AF
            or 0xF900 <= o <= 0xFAFF or 0xFF00 <= o <= 0xFFEF
            or 0x20000 <= o <= 0x2FA1F)


class _ReportPDF(FPDF):
    def __init__(self, report_id, date, total_pages=None):
        super().__init__(orientation="P", unit="mm", format="A4")
        self.report_id = str(report_id)
        self.report_date = date
        for style, name in FONTS.items():
            self.add_font("DejaVu", style, str(FONT_DIR / name))
        self.coverage = _font_coverage()
        self.cjk_coverage = frozenset()
        self.char_cache = {}
        self.width_cache = {}
        self.c_margin = 0
        self.set_margins(20, 30, 20)
        self.set_auto_page_break(auto=False)
        # El pie se dibuja con text(), que no sustituye {nb}; el total se pasa en una segunda pasada.
        self.total_pages = total_pages
        self.set_title("Ensayia - Informe de simulación")
        self.set_author("Ensayia")
        self.set_creator("Ensayia")

    @staticmethod
    def prepare(text):
        text = unicodedata.normalize("NFC", str(text or ""))
        text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", "    ")
        # Conservar guiones y espacios especiales; quitar caracteres de control.
        return "".join(
            c for c in text
            if c == "\n" or unicodedata.category(c) not in ("Cc", "Cs", "Cf")
        )

    def _char(self, ch):
        cached = self.char_cache.get(ch)
        if cached is not None:
            return cached
        result = (ch, "DejaVu")
        if ord(ch) not in self.coverage:
            if not self.cjk_coverage:
                data, coverage = _cjk_font()
                if data:
                    try:
                        with tempfile.TemporaryDirectory(prefix="ensayia-font-") as folder:
                            font_path = Path(folder) / "fallback.ttf"
                            font_path.write_bytes(data)
                            for s in FONTS:
                                self.add_font("Fallback", s, str(font_path))
                        self.cjk_coverage = coverage
                    except Exception:
                        self.cjk_coverage = frozenset({0})
                else:
                    self.cjk_coverage = frozenset({0})
            if ord(ch) in self.cjk_coverage:
                result = (ch, "Fallback")
            else:
                decomposed = "".join(
                    c for c in unicodedata.normalize("NFKD", ch)
                    if not unicodedata.combining(c)
                )
                if decomposed and all(ord(c) in self.coverage for c in decomposed):
                    result = (decomposed, "DejaVu")
                else:
                    result = ("", "DejaVu")
        self.char_cache[ch] = result
        return result

    def segments(self, text):
        result = []
        for ch in text:
            value, family = self._char(ch)
            if not value:
                continue
            if result and result[-1][1] == family:
                result[-1][0] += value
            else:
                result.append([value, family])
        return result

    def width(self, text, style="", size=10.5):
        key = (text, style, size)
        if key not in self.width_cache:
            total = 0.0
            for part, family in self.segments(text):
                self.set_font(family, style, size)
                total += self.get_string_width(part)
            self.width_cache[key] = total
        return self.width_cache[key]

    def draw(self, x, y, text, style="", size=10.5, color=BODY, height=5.8):
        self.set_text_color(*color)
        for part, family in self.segments(text):
            self.set_font(family, style, size)
            self.text(x, y + height * 0.76, part)
            x += self.get_string_width(part)
        return x

    def header(self):
        label = "ENSAYIA · INFORME DE SIMULACIÓN"
        self.draw(20, 13, label, "B", 8, ACCENT, 4)
        # La cabecera muestra solo la fecha: el ID interno (report_...) no se expone.
        meta = self.prepare(str(self.report_date)).replace("\n", " ")
        w = self.width(meta, "", 7.5)
        if w > 90:
            while meta and self.width(meta + "…", "", 7.5) > 90:
                meta = meta[:-1]
            meta += "…"
            w = self.width(meta, "", 7.5)
        self.draw(self.w - 20 - w, 13, meta, "", 7.5, MUTED, 4)
        self.set_draw_color(*RULE)
        self.set_line_width(0.2)
        self.line(20, 22, self.w - 20, 22)
        self.set_xy(20, 30)

    def footer(self):
        self.set_draw_color(*RULE)
        self.set_line_width(0.2)
        self.line(20, self.h - 17, self.w - 20, self.h - 17)
        self.draw(20, self.h - 14.5, "ensayia.com", "", 8, MUTED, 4)
        total = self.total_pages if self.total_pages else self.page_no()
        label = f"Página {self.page_no()} de {total}"
        self.draw(self.w - 20 - self.width(label, "", 8), self.h - 14.5, label, "", 8, MUTED, 4)

    def ensure(self, height):
        if self.y + height > self.h - 23:
            self.add_page()

    def keep_heading(self, minimum=32):
        """Evita títulos huérfanos: si quedan menos de `minimum` mm, pasa de página."""
        bottom = self.h - 23
        if bottom - self.y < minimum and self.y > self.t_margin + 1:
            self.add_page()

    def layout(self, runs, available, size):
        # Conservar unidas las palabras y la puntuación aunque cambie el estilo.
        words = []
        current = []
        space_before = False

        def finish():
            nonlocal current, space_before
            if current:
                words.append((space_before, current))
                current = []
                space_before = False

        for text, style in runs:
            for token in re.findall(r"\n|[ \t\u00a0]+|[^\s]+|[\u2028]", self.prepare(text)):
                if token == "\n":
                    finish()
                    words.append((False, None))
                elif token.isspace():
                    finish()
                    space_before = True
                else:
                    pieces = []
                    for ch in token:
                        if _is_cjk(ch):
                            pieces.append(ch)
                        elif pieces and not _is_cjk(pieces[-1][-1]):
                            pieces[-1] += ch
                        else:
                            pieces.append(ch)
                    for piece in pieces:
                        if current and (_is_cjk(piece[0]) or _is_cjk(current[-1][0][-1])):
                            finish()
                        current.append((piece, style, self.width(piece, style, size)))
        finish()

        lines, line, used = [], [], 0.0
        for space, word in words:
            if word is None:
                lines.append(line)
                line, used = [], 0.0
                continue
            ww = sum(t[2] for t in word)
            gap = self.width(" ", word[0][1], size) if space and line else 0
            if line and used + gap + ww > available:
                lines.append(line)
                line, used, gap = [], 0.0, 0
            if gap:
                line.append((" ", word[0][1], gap))
                used += gap
            if ww <= available:
                line.extend(word)
                used += ww
                continue
            for text, style, _ in word:
                for ch in text:
                    cw = self.width(ch, style, size)
                    if line and used + cw > available:
                        lines.append(line)
                        line, used = [], 0.0
                    line.append((ch, style, cw))
                    used += cw
        if line:
            lines.append(line)
        return lines

    def paragraph(self, text, *, size=10.5, height=5.8, bold=False,
                  color=BODY, indent=0, marker=None, quote=False, after=3.2,
                  keep_next=False, literal=False):
        text = self.prepare(text)
        runs = [(text, _style(bold))] if literal else parse_inline(text, bold=bold)
        available = self.w - 40 - indent - (4 if quote else 0)
        lines = self.layout(runs, available, size)
        if not lines:
            return

        if keep_next:
            self.ensure(min(height * len(lines) + 15, 100))
        else:
            self.ensure(height * min(len(lines), 2) + (1 if quote else 0))

        if quote:
            self._quote_pad(indent)
        for idx, line in enumerate(lines):
            before = self.page_no()
            self.ensure(height + (1 if quote else 0))
            if quote and self.page_no() != before:
                self._quote_pad(indent)
            y = self.y
            if quote:
                self.set_fill_color(243, 248, 248)
                self.rect(20, y, self.w - 40, height, style="F")
                self.set_fill_color(*ACCENT)
                self.rect(20, y, 0.9, height, style="F")
            if idx == 0 and marker:
                self.draw(20 + max(0, indent - 7), y, marker, "", size, ACCENT, height)
            merged = []
            for fragment, style, w in line:
                if merged and merged[-1][1] == style:
                    merged[-1][0] += fragment
                    merged[-1][2] += w
                else:
                    merged.append([fragment, style, w])
            x = 20 + indent
            for fragment, style, w in merged:
                self.draw(x, y, fragment, style, size, color, height)
                x += w
            self.set_y(y + height)
        if quote:
            self._quote_pad(indent)
        self.set_y(self.y + after)

    def _quote_pad(self, indent):
        self.set_fill_color(243, 248, 248)
        self.rect(20, self.y, self.w - 40, 1, style="F")
        self.set_fill_color(*ACCENT)
        self.rect(20, self.y, 0.9, 1, style="F")
        self.set_y(self.y + 1)

    def rule(self):
        self.ensure(6)
        self.set_draw_color(*RULE)
        self.set_line_width(0.2)
        self.line(20, self.y + 1, self.w - 20, self.y + 1)
        self.set_y(self.y + 5)


def _cells(line):
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", s)]


def _is_block(line):
    s = line.strip()
    return bool(
        not s or HEADING.match(line) or LIST.match(line) or HR.match(line)
        or FENCE.match(line) or s.startswith(">")
    )


def render_report_pdf(markdown, report_id, date=None, title=None):
    """Genera el PDF en memoria y devuelve sus bytes."""
    formatted_date = _format_date(date)
    first_pass = _render_report_pdf(markdown, report_id, formatted_date, title, None)
    total = first_pass.page_no()
    pdf = _render_report_pdf(markdown, report_id, formatted_date, title, total)
    return bytes(pdf.output())


def _render_report_pdf(markdown, report_id, formatted_date, title, total_pages):
    pdf = _ReportPDF(report_id, formatted_date, total_pages)
    lines = pdf.prepare(markdown).split("\n")
    pdf.add_page()

    if title and not any(
        (m := HEADING.match(line)) and len(m.group(1)) == 1 for line in lines
    ):
        lines = [f"# {title}", ""] + lines
    for line in lines:
        m = HEADING.match(line)
        if m and m.group(2):
            pdf.set_title("".join(t for t, _ in parse_inline(m.group(2))))
            break

    i = 0
    seen_title = None
    while i < len(lines):
        raw = lines[i]
        s = raw.strip()
        if not s:
            i += 1
            continue

        fence = FENCE.match(raw)
        if fence:
            marker = fence.group(1)[0]
            i += 1
            code = []
            while i < len(lines) and not re.match(r"^\s*" + re.escape(marker) + r"{3,}\s*$", lines[i]):
                code.append(lines[i])
                i += 1
            i += 1
            if code:
                pdf.paragraph("\n".join(code), size=9, height=5, indent=3, literal=True)
            continue

        if HR.match(raw):
            pdf.rule()
            i += 1
            continue

        # Encabezados sin espacio ("###Título") también deben renderizarse como títulos.
        heading = HEADING.match(raw) or re.match(r"^\s{0,3}(#{1,6})([^\s#].*)$", raw)
        if heading:
            level = len(heading.group(1))
            text = re.sub(r"\s+#+\s*$", "", heading.group(2) or "").strip()
            normalized = "".join(t for t, _ in parse_inline(text)).strip().casefold()
            if level == 1:
                if seen_title is not None and normalized and normalized == seen_title:
                    i += 1
                    continue
                if seen_title is None:
                    seen_title = normalized
            if text:
                text = text.replace("**", "").replace("`", "").strip()
                pdf.keep_heading(32)
                if level == 1:
                    pdf.paragraph(text, size=21, height=9.2, bold=True, color=DARK, after=5, keep_next=True)
                elif level == 2:
                    pdf.ensure(30)
                    pdf.set_y(pdf.y + 2.5)
                    pdf.paragraph(text, size=15, height=7.2, bold=True, color=ACCENT, after=3, keep_next=True)
                else:
                    pdf.ensure(25)
                    pdf.set_y(pdf.y + 1)
                    pdf.paragraph(text, size=12, height=6.2, bold=True, color=DARK, after=2.2, keep_next=True)
            i += 1
            continue

        if s.startswith(">"):
            quoted = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                quoted.append(re.sub(r"^(?:\s*>\s?)+", "", lines[i]))
                i += 1
            group = []

            def flush_quote():
                if group:
                    pdf.paragraph(" ".join(group), size=10, height=5.5,
                                  color=(65, 78, 86), indent=5, quote=True, after=2.8)
                    group.clear()

            for q in quoted:
                qm = LIST.match(q)
                qh = HEADING.match(q)
                if not q.strip() or qm or qh:
                    flush_quote()
                if q.strip():
                    if qm:
                        bullet = qm.group(2) if qm.group(2)[0].isdigit() else "•"
                        group.append(bullet + " " + qm.group(3))
                    elif qh:
                        group.append(qh.group(2) or "")
                    else:
                        group.append(q.strip())
            flush_quote()
            continue

        if "|" in raw and i + 1 < len(lines) and TABLE_SEP.match(lines[i + 1]):
            headers = _cells(raw)
            i += 2
            rows = []
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                rows.append(_cells(lines[i]))
                i += 1
            if not rows:
                pdf.paragraph(" · ".join(headers), bold=True)
            for row in rows:
                parts = []
                for idx, cell in enumerate(row):
                    label = "".join(t for t, _ in parse_inline(headers[idx])) if idx < len(headers) else ""
                    parts.append(f"**{label}:** {cell}" if label else cell)
                pdf.paragraph(" · ".join(parts), size=10, after=2.5)
            continue

        item = LIST.match(raw)
        if item:
            depth = min(len(item.group(1)) // 2, 4)
            symbol = item.group(2)
            marker = symbol if symbol[0].isdigit() else "•"
            parts = [item.group(3)]
            i += 1
            while i < len(lines) and lines[i].strip() and not _is_block(lines[i]):
                parts.append(lines[i].strip())
                i += 1
            text = " ".join(parts)
            text = re.sub(r"^\[ \]\s+", "", text)
            text = re.sub(r"^\[[xX]\]\s+", "✓ ", text)
            indent = max(8 if not symbol[0].isdigit() else 9, pdf.width(marker) + 3)
            pdf.paragraph(text, indent=indent + depth * 7, marker=marker, after=1.8)
            if i >= len(lines) or not LIST.match(lines[i]):
                pdf.set_y(pdf.y + 1.3)
            continue

        parts = [s]
        i += 1
        while i < len(lines) and not _is_block(lines[i]):
            if "|" in lines[i] and i + 1 < len(lines) and TABLE_SEP.match(lines[i + 1]):
                break
            parts.append(lines[i].strip())
            i += 1
        pdf.paragraph(" ".join(parts))

    return pdf
