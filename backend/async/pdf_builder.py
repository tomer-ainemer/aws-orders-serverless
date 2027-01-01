"""Zero-dependency pure-Python PDF 1.4 generator for Deleted Orders Summary Reports."""

import textwrap


def _pdf_escape(text):
    """Sanitize and escape text for PDF WinAnsi string literals."""
    if text is None:
        text = ""
    safe = str(text).replace("\r", " ").replace("\n", " ")
    # Replace characters outside printable Latin-1 cleanly so PDF rendering never fails
    encoded_chars = []
    for ch in safe:
        code = ord(ch)
        if 32 <= code <= 126:
            encoded_chars.append(ch)
        elif 160 <= code <= 255:
            encoded_chars.append(ch)
        else:
            encoded_chars.append("?")
    cleaned = "".join(encoded_chars)
    return cleaned.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _format_price(raw_price):
    try:
        return f"${float(raw_price):.2f}"
    except (TypeError, ValueError):
        return str(raw_price or "0.00")


def build_deleted_orders_pdf(business_id, business_email, generated_at, deleted_orders):
    """
    Build a valid multi-page PDF 1.4 document summarizing deleted orders.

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

    # Build logical lines as (font_key, font_size, y_step, text)
    # font_key: "F1" = Helvetica, "F2" = Helvetica-Bold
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
        lines.append(("F1", 10, 14, f"    Customer: {order.get('customer_name', '')}"))
        desc = order.get("product_description", "")
        wrapped = textwrap.wrap(f"Product: {desc}", width=80) or ["Product: "]
        for wline in wrapped:
            lines.append(("F1", 10, 14, f"    {wline}"))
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

    # Paginate lines into page content streams
    pages_ops = []
    current_ops = []
    cursor_y = margin_top

    for font_key, font_size, y_step, text in lines:
        if cursor_y - y_step < margin_bottom and current_ops:
            pages_ops.append(current_ops)
            current_ops = []
            cursor_y = margin_top
        escaped = _pdf_escape(text)
        current_ops.append(
            f"BT /{font_key} {font_size} Tf {margin_left} {cursor_y} Td ({escaped}) Tj ET"
        )
        cursor_y -= y_step

    if current_ops or not pages_ops:
        pages_ops.append(current_ops)

    # Add page footers
    total_pages = len(pages_ops)
    for page_num, ops in enumerate(pages_ops, start=1):
        footer = _pdf_escape(f"Page {page_num} of {total_pages} - Serverless Orders Management")
        ops.append(f"BT /F1 8 Tf {margin_left} 30 Td ({footer}) Tj ET")

    # Assemble PDF objects
    # Object IDs:
    # 1: Catalog
    # 2: Pages
    # 3: Font F1 (Helvetica)
    # 4: Font F2 (Helvetica-Bold)
    # Then for each page i (0-based):
    #   page_obj_id = 5 + i*2
    #   content_obj_id = 6 + i*2
    objects = {}
    objects[3] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"
    objects[4] = (
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"
    )

    page_refs = []
    for idx, ops in enumerate(pages_ops):
        page_id = 5 + idx * 2
        content_id = 6 + idx * 2
        page_refs.append(f"{page_id} 0 R")

        stream_bytes = ("\n".join(ops) + "\n").encode("latin-1", errors="replace")
        objects[content_id] = (
            f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"endstream"
        )
        objects[page_id] = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {page_width} {page_height}] "
            f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents {content_id} 0 R >>"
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
