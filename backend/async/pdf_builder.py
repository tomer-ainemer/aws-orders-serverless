"""Zero-dependency pure-Python PDF 1.4 generator with full Unicode & Hebrew RTL support."""

from pathlib import Path
import re
import struct
import textwrap
import zlib

FONT_PATH = Path(__file__).resolve().parent / "LiberationSans-Regular.ttf"

_BRACKET_MIRROR = str.maketrans("()[]{}<>", ")(][}{><")
_HEBREW_RE = re.compile(r"[\u0590-\u05FF]")
_LATIN_RE = re.compile(r"[A-Za-z]")
# Split an RTL string into LTR chunks (Latin words/numbers/codes) vs RTL chunks
_LTR_RUN_RE = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9_./:@$%+#\-]*(?:\s+[A-Za-z0-9][A-Za-z0-9_./:@$%+#\-]*)*"
)
# Split an LTR string into Hebrew runs (including inner spaces/quotes/hyphens)
_RTL_RUN_RE = re.compile(r"[\u0590-\u05FF]+(?:[\s'\"\-()]+[\u0590-\u05FF]+)*")

_CACHED_TTF = None


class _TrueTypeFont:
    """Minimal pure-Python TrueType parser for PDF Type0 / CIDFontType2 embedding."""

    def __init__(self, path):
        self.raw = Path(path).read_bytes()
        self.tables = self._parse_tables(self.raw)
        self.units_per_em, self.bbox = self._parse_head()
        self.ascent, self.descent, num_hmetrics = self._parse_hhea()
        self.num_glyphs = self._parse_maxp()
        self.widths = self._parse_hmtx(num_hmetrics)
        self.cmap = self._parse_cmap_format4()
        self.cap_height = self._scale(int(self.ascent * 0.72))

    @staticmethod
    def _parse_tables(data):
        num_tables = struct.unpack(">H", data[4:6])[0]
        tables = {}
        for i in range(num_tables):
            off = 12 + i * 16
            tag = data[off : off + 4].decode("ascii", errors="ignore")
            t_off, t_len = struct.unpack(">II", data[off + 8 : off + 16])
            tables[tag] = (t_off, t_len)
        return tables

    def _scale(self, val):
        return int(round(val * 1000.0 / self.units_per_em))

    def _parse_head(self):
        off = self.tables["head"][0]
        units_per_em = struct.unpack(">H", self.raw[off + 18 : off + 20])[0]
        x_min, y_min, x_max, y_max = struct.unpack(">hhhh", self.raw[off + 36 : off + 44])
        self.units_per_em = units_per_em
        bbox = [self._scale(x_min), self._scale(y_min), self._scale(x_max), self._scale(y_max)]
        return units_per_em, bbox

    def _parse_hhea(self):
        off = self.tables["hhea"][0]
        ascent, descent = struct.unpack(">hh", self.raw[off + 4 : off + 8])
        num_hmetrics = struct.unpack(">H", self.raw[off + 34 : off + 36])[0]
        return ascent, descent, num_hmetrics

    def _parse_maxp(self):
        off = self.tables["maxp"][0]
        return struct.unpack(">H", self.raw[off + 4 : off + 6])[0]

    def _parse_hmtx(self, num_hmetrics):
        off = self.tables["hmtx"][0]
        widths = []
        last_adv = 600
        for i in range(num_hmetrics):
            adv = struct.unpack(">H", self.raw[off + i * 4 : off + i * 4 + 2])[0]
            last_adv = self._scale(adv)
            widths.append(last_adv)
        while len(widths) < self.num_glyphs:
            widths.append(last_adv)
        return widths

    def _parse_cmap_format4(self):
        cmap_off = self.tables["cmap"][0]
        n_sub = struct.unpack(">H", self.raw[cmap_off + 2 : cmap_off + 4])[0]
        sub_off = None
        for i in range(n_sub):
            p_id, e_id, off = struct.unpack(
                ">HHI", self.raw[cmap_off + 4 + i * 8 : cmap_off + 12 + i * 8]
            )
            if (p_id, e_id) in ((3, 1), (0, 3)):
                sub_off = cmap_off + off
                break
        if sub_off is None:
            raise RuntimeError("TrueType font lacks Unicode BMP cmap subtable.")

        fmt = struct.unpack(">H", self.raw[sub_off : sub_off + 2])[0]
        if fmt != 4:
            raise RuntimeError(f"Unsupported TrueType cmap format: {fmt}")

        seg_count = struct.unpack(">H", self.raw[sub_off + 6 : sub_off + 8])[0] // 2
        end_pos = sub_off + 14
        start_pos = end_pos + seg_count * 2 + 2
        delta_pos = start_pos + seg_count * 2
        ro_pos = delta_pos + seg_count * 2

        end_codes = struct.unpack(f">{seg_count}H", self.raw[end_pos : end_pos + seg_count * 2])
        start_codes = struct.unpack(
            f">{seg_count}H", self.raw[start_pos : start_pos + seg_count * 2]
        )
        id_deltas = struct.unpack(
            f">{seg_count}h", self.raw[delta_pos : delta_pos + seg_count * 2]
        )
        id_ros = struct.unpack(f">{seg_count}H", self.raw[ro_pos : ro_pos + seg_count * 2])

        cmap = {}
        for i in range(seg_count):
            if start_codes[i] == 0xFFFF:
                break
            for cp in range(start_codes[i], end_codes[i] + 1):
                if id_ros[i] == 0:
                    gid = (cp + id_deltas[i]) & 0xFFFF
                else:
                    addr = ro_pos + i * 2 + id_ros[i] + (cp - start_codes[i]) * 2
                    gid = struct.unpack(">H", self.raw[addr : addr + 2])[0]
                    if gid != 0:
                        gid = (gid + id_deltas[i]) & 0xFFFF
                if gid != 0:
                    cmap[cp] = gid
        return cmap


def _get_unicode_font():
    global _CACHED_TTF
    if _CACHED_TTF is None and FONT_PATH.is_file():
        _CACHED_TTF = _TrueTypeFont(FONT_PATH)
    return _CACHED_TTF


def _is_latin1_printable(text):
    for ch in text:
        code = ord(ch)
        if not ((32 <= code <= 126) or (160 <= code <= 255)):
            return False
    return True


def _sanitize_line(text):
    if text is None:
        return ""
    return str(text).replace("\r", " ").replace("\n", " ")


def _pdf_escape_latin1(text):
    """Sanitize and escape text for PDF WinAnsi string literals."""
    safe = _sanitize_line(text)
    encoded_chars = []
    for ch in safe:
        code = ord(ch)
        if (32 <= code <= 126) or (160 <= code <= 255):
            encoded_chars.append(ch)
        else:
            encoded_chars.append("?")
    cleaned = "".join(encoded_chars)
    return cleaned.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _reverse_rtl_chunk(chunk):
    return chunk.translate(_BRACKET_MIRROR)[::-1]


def _reorder_value_for_pdf(value):
    """
    Convert logical Unicode text (Hebrew, English, or mixed) into visual
    left-to-right draw order for PDF Tj operators.
    """
    clean = _sanitize_line(value)
    if not _HEBREW_RE.search(clean):
        return clean

    # Detect whether the value starts with Hebrew (RTL-dominant) or Latin (LTR-dominant)
    first_he = _HEBREW_RE.search(clean)
    first_la = _LATIN_RE.search(clean)
    is_rtl_dominant = first_la is None or first_he.start() < first_la.start()

    if is_rtl_dominant:
        # Split into LTR runs (kept forward) and RTL runs (reversed); lay runs out RTL
        parts = []
        pos = 0
        for m in _LTR_RUN_RE.finditer(clean):
            if m.start() > pos:
                parts.append(_reverse_rtl_chunk(clean[pos : m.start()]))
            parts.append(m.group(0))
            pos = m.end()
        if pos < len(clean):
            parts.append(_reverse_rtl_chunk(clean[pos:]))
        return "".join(reversed(parts))

    # LTR-dominant value containing Hebrew phrase(s): keep overall LTR order, reverse Hebrew runs
    return _RTL_RUN_RE.sub(lambda m: _reverse_rtl_chunk(m.group(0)), clean)


def _encode_unicode_hex(text, ttf, used_gids):
    """Encode a Unicode string to Identity-H 4-hex-digit glyph IDs and track used glyphs."""
    safe = _sanitize_line(text)
    fallback_gid = ttf.cmap.get(ord("?"), 0)
    hex_chunks = []
    for ch in safe:
        cp = ord(ch)
        gid = ttf.cmap.get(cp, fallback_gid)
        used_gids.setdefault(gid, cp if gid != fallback_gid or ch == "?" else ord("?"))
        hex_chunks.append(f"{gid:04X}")
    return "".join(hex_chunks)


def _build_tounicode_cmap(used_gids):
    """Build a PDF /ToUnicode CMap stream mapping used GIDs back to Unicode codepoints."""
    items = sorted(used_gids.items())
    lines = [
        "/CIDInit /ProcSet findresource begin",
        "12 dict begin",
        "begincmap",
        "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def",
        "/CMapName /Adobe-Identity-UCS def",
        "/CMapType 2 def",
        "1 begincodespacerange",
        "<0000> <FFFF>",
        "endcodespacerange",
    ]
    # PDF spec limits beginbfchar sections to 100 entries each
    for start in range(0, len(items), 100):
        chunk = items[start : start + 100]
        lines.append(f"{len(chunk)} beginbfchar")
        for gid, cp in chunk:
            lines.append(f"<{gid:04X}> <{cp:04X}>")
        lines.append("endbfchar")
    lines.extend(
        [
            "endcmap",
            "CMapName currentdict /CMap defineresource pop",
            "end",
            "end",
        ]
    )
    return ("\n".join(lines) + "\n").encode("ascii")


def _format_price(raw_price):
    try:
        return f"${float(raw_price):.2f}"
    except (TypeError, ValueError):
        return str(raw_price or "0.00")


def build_deleted_orders_pdf(business_id, business_email, generated_at, deleted_orders):
    """
    Build a valid multi-page PDF 1.4 document summarizing deleted orders.
    Uses standard Helvetica for Latin-1 lines and embeds LiberationSans TrueType
    (Type0 / CIDFontType2) automatically whenever Hebrew or Unicode text appears.

    Returns raw PDF bytes.
    """
    page_width = 612   # US Letter width (pt)
    page_height = 792  # US Letter height (pt)
    margin_left = 48
    margin_top = 744
    margin_bottom = 54

    total_value = 0.0
    for order in deleted_orders:
        try:
            total_value += float(order.get("price", 0))
        except (TypeError, ValueError):
            pass

    # Logical lines as (font_key, font_size, y_step, text)
    # font_key: "F1" = Helvetica (or F3 Unicode if non-Latin-1), "F2" = Helvetica-Bold
    lines = [
        ("F2", 18, 24, "Deleted Orders Summary Report"),
        ("F1", 10, 15, f"Business Email: {business_email or 'N/A'}"),
        ("F1", 10, 15, f"Business ID: {business_id}"),
        ("F1", 10, 15, f"Generated At (UTC): {generated_at}"),
        (
            "F2",
            11,
            20,
            f"Total Deleted Orders: {len(deleted_orders)}   |   Total Value: ${total_value:.2f}",
        ),
        ("F1", 10, 14, "-" * 86),
    ]

    for idx, order in enumerate(deleted_orders, start=1):
        lines.append(
            (
                "F2",
                11,
                16,
                f"#{idx}  Order ID: {order.get('order_id', '')}   |   Price: {_format_price(order.get('price'))}",
            )
        )
        cust_visual = _reorder_value_for_pdf(order.get("customer_name", ""))
        lines.append(("F1", 10, 14, f"    Customer: {cust_visual}"))

        desc_raw = _sanitize_line(order.get("product_description", ""))
        wrapped_desc = textwrap.wrap(desc_raw, width=68) or [""]
        for w_idx, wline in enumerate(wrapped_desc):
            prefix = "    Product: " if w_idx == 0 else "             "
            lines.append(("F1", 10, 14, f"{prefix}{_reorder_value_for_pdf(wline)}"))

        lines.append(
            (
                "F1",
                9,
                13,
                f"    Created: {order.get('creation_date', '')}   |   "
                f"Last Modified: {order.get('last_modified_date', '')}   |   "
                f"Deleted: {order.get('deleted_at', '')}",
            )
        )
        lines.append(("F1", 9, 12, "-" * 86))

    # Determine whether any line needs the embedded Unicode/Hebrew TrueType font
    needs_unicode = any(not _is_latin1_printable(_sanitize_line(t)) for _, _, _, t in lines)
    ttf = _get_unicode_font() if needs_unicode else None
    used_gids = {}

    # Paginate lines into page content streams
    pages_ops = []
    current_ops = []
    cursor_y = margin_top

    for font_key, font_size, y_step, text in lines:
        if cursor_y - y_step < margin_bottom and current_ops:
            pages_ops.append(current_ops)
            current_ops = []
            cursor_y = margin_top

        clean = _sanitize_line(text)
        if ttf is not None and not _is_latin1_printable(clean):
            hex_glyphs = _encode_unicode_hex(clean, ttf, used_gids)
            current_ops.append(
                f"BT /F3 {font_size} Tf {margin_left} {cursor_y} Td <{hex_glyphs}> Tj ET"
            )
        else:
            escaped = _pdf_escape_latin1(clean)
            current_ops.append(
                f"BT /{font_key} {font_size} Tf {margin_left} {cursor_y} Td ({escaped}) Tj ET"
            )
        cursor_y -= y_step

    if current_ops or not pages_ops:
        pages_ops.append(current_ops)

    # Add page footers
    total_pages = len(pages_ops)
    for page_num, ops in enumerate(pages_ops, start=1):
        footer = _pdf_escape_latin1(f"Page {page_num} of {total_pages} - Serverless Orders Management")
        ops.append(f"BT /F1 8 Tf {margin_left} 30 Td ({footer}) Tj ET")

    # Assemble PDF objects:
    # 1: Catalog, 2: Pages, 3: F1 (Helvetica), 4: F2 (Helvetica-Bold)
    objects = {
        3: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        4: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
    }
    next_id = 5
    font_resource_entries = ["/F1 3 0 R", "/F2 4 0 R"]

    # Embed F3 (LiberationSans TrueType Type0 CIDFontType2) only when Unicode/Hebrew is used
    if ttf is not None and used_gids:
        f3_type0_id = next_id
        f3_cid_id = next_id + 1
        f3_desc_id = next_id + 2
        f3_file_id = next_id + 3
        f3_tounicode_id = next_id + 4
        next_id += 5

        compressed_font = zlib.compress(ttf.raw, level=6)
        objects[f3_file_id] = (
            f"<< /Length {len(compressed_font)} /Length1 {len(ttf.raw)} /Filter /FlateDecode >>\n"
            f"stream\n"
        ).encode("ascii") + compressed_font + b"\nendstream"

        bx0, by0, bx1, by1 = ttf.bbox
        objects[f3_desc_id] = (
            f"<< /Type /FontDescriptor /FontName /LiberationSans /Flags 32 "
            f"/FontBBox [{bx0} {by0} {bx1} {by1}] /ItalicAngle 0 "
            f"/Ascent {ttf._scale(ttf.ascent)} /Descent {ttf._scale(ttf.descent)} "
            f"/CapHeight {ttf.cap_height} /StemV 80 "
            f"/FontFile2 {f3_file_id} 0 R >>"
        ).encode("ascii")

        w_entries = " ".join(
            f"{gid} [{ttf.widths[gid] if gid < len(ttf.widths) else 600}]"
            for gid in sorted(used_gids)
        )
        objects[f3_cid_id] = (
            f"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /LiberationSans "
            f"/CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> "
            f"/FontDescriptor {f3_desc_id} 0 R /DW 600 "
            f"/W [{w_entries}] /CIDToGIDMap /Identity >>"
        ).encode("ascii")

        tounicode_bytes = zlib.compress(_build_tounicode_cmap(used_gids), level=6)
        objects[f3_tounicode_id] = (
            f"<< /Length {len(tounicode_bytes)} /Filter /FlateDecode >>\nstream\n".encode("ascii")
            + tounicode_bytes
            + b"\nendstream"
        )

        objects[f3_type0_id] = (
            f"<< /Type /Font /Subtype /Type0 /BaseFont /LiberationSans "
            f"/Encoding /Identity-H /DescendantFonts [{f3_cid_id} 0 R] "
            f"/ToUnicode {f3_tounicode_id} 0 R >>"
        ).encode("ascii")

        font_resource_entries.append(f"/F3 {f3_type0_id} 0 R")

    font_dict_str = " ".join(font_resource_entries)
    page_refs = []
    for ops in pages_ops:
        page_id = next_id
        content_id = next_id + 1
        next_id += 2
        page_refs.append(f"{page_id} 0 R")

        stream_bytes = ("\n".join(ops) + "\n").encode("latin-1", errors="replace")
        objects[content_id] = (
            f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"endstream"
        )
        objects[page_id] = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {page_width} {page_height}] "
            f"/Resources << /Font << {font_dict_str} >> >> /Contents {content_id} 0 R >>"
        ).encode("ascii")

    objects[2] = (
        f"<< /Type /Pages /Kids [{' '.join(page_refs)}] /Count {len(page_refs)} >>"
    ).encode("ascii")
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"

    # Serialize PDF with exact xref byte offsets
    output = bytearray()
    output.extend(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")

    max_obj_id = max(objects.keys())
    offsets = [0] * (max_obj_id + 1)

    for obj_id in range(1, max_obj_id + 1):
        offsets[obj_id] = len(output)
        output.extend(f"{obj_id} 0 obj\n".encode("ascii"))
        output.extend(objects[obj_id])
        output.extend(b"\nendobj\n")

    xref_offset = len(output)
    output.extend(f"xref\n0 {max_obj_id + 1}\n".encode("ascii"))
    output.extend(b"0000000000 65535 f \n")
    for obj_id in range(1, max_obj_id + 1):
        output.extend(f"{offsets[obj_id]:010d} 00000 n \n".encode("ascii"))

    output.extend(
        (
            f"trailer\n<< /Size {max_obj_id + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_offset}\n%%EOF\n"
        ).encode("ascii")
    )
    return bytes(output)
