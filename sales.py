from __future__ import annotations

import io
import sqlite3
from datetime import date, datetime

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas


class SalesError(ValueError):
    pass


def _parse_quantity(value: str) -> int:
    try:
        quantity = int(value)
    except (TypeError, ValueError) as exc:
        raise SalesError("Quantity must be a whole number.") from exc

    if quantity <= 0:
        raise SalesError("Quantity must be greater than zero.")
    return quantity


def generate_invoice_number() -> str:
    current_time = datetime.now()
    return f"INV-{current_time.strftime('%Y%m%d-%H%M%S')}-{current_time.microsecond // 1000:03d}"


def add_product_to_cart(cart: list[dict], product, quantity_value: str) -> list[dict]:
    quantity = _parse_quantity(quantity_value)

    existing_item = next(
        (item for item in cart if item["product_code"] == product["product_id"]),
        None,
    )
    existing_quantity = existing_item["quantity"] if existing_item else 0

    if existing_quantity + quantity > product["stock"]:
        raise SalesError(
            f"Only {product['stock']} unit(s) of {product['name']} are available right now."
        )

    if existing_item:
        existing_item["quantity"] += quantity
        existing_item["subtotal"] = round(existing_item["quantity"] * existing_item["price"], 2)
    else:
        cart.append(
            {
                "product_db_id": product["id"],
                "product_code": product["product_id"],
                "name": product["name"],
                "price": round(product["price"], 2),
                "quantity": quantity,
                "subtotal": round(product["price"] * quantity, 2),
            }
        )

    return cart


def remove_product_from_cart(cart: list[dict], product_code: str) -> list[dict]:
    return [item for item in cart if item["product_code"] != product_code]


def calculate_cart_total(cart: list[dict]) -> float:
    return round(sum(item["subtotal"] for item in cart), 2)


def finalize_sale(connection: sqlite3.Connection, cart: list[dict]) -> dict:
    if not cart:
        raise SalesError("Your bill cart is empty.")

    invoice_number = generate_invoice_number()
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    total_amount = calculate_cart_total(cart)

    for item in cart:
        product = connection.execute(
            "SELECT id, name, stock FROM products WHERE id = ?",
            (item["product_db_id"],),
        ).fetchone()

        if product is None:
            raise SalesError(f"{item['name']} no longer exists in inventory.")
        if product["stock"] < item["quantity"]:
            raise SalesError(
                f"Cannot complete checkout. {product['name']} has only {product['stock']} unit(s) left."
            )

    with connection:
        sale_cursor = connection.execute(
            """
            INSERT INTO sales (invoice_number, total_amount, timestamp)
            VALUES (?, ?, ?)
            """,
            (invoice_number, total_amount, timestamp),
        )
        sale_id = sale_cursor.lastrowid

        for item in cart:
            connection.execute(
                """
                INSERT INTO sales_items (sale_id, product_id, quantity, price)
                VALUES (?, ?, ?, ?)
                """,
                (
                    sale_id,
                    item["product_db_id"],
                    item["quantity"],
                    item["price"],
                ),
            )
            connection.execute(
                "UPDATE products SET stock = stock - ? WHERE id = ?",
                (item["quantity"], item["product_db_id"]),
            )

    sale = get_sale_by_invoice(connection, invoice_number)
    if sale is None:
        raise SalesError("The sale was saved, but the generated invoice could not be reloaded.")
    return sale


def get_sale_by_invoice(connection: sqlite3.Connection, invoice_number: str):
    sale = connection.execute(
        """
        SELECT id, invoice_number, total_amount, timestamp
        FROM sales
        WHERE invoice_number = ?
        """,
        (invoice_number,),
    ).fetchone()

    if sale is None:
        return None

    items = connection.execute(
        """
        SELECT
            si.quantity,
            si.price,
            p.name,
            p.product_id,
            (si.quantity * si.price) AS subtotal
        FROM sales_items si
        JOIN products p ON p.id = si.product_id
        WHERE si.sale_id = ?
        ORDER BY p.name COLLATE NOCASE
        """,
        (sale["id"],),
    ).fetchall()

    return {
        "id": sale["id"],
        "invoice_number": sale["invoice_number"],
        "total_amount": round(sale["total_amount"], 2),
        "timestamp": sale["timestamp"],
        "items": [
            {
                "name": item["name"],
                "product_id": item["product_id"],
                "quantity": item["quantity"],
                "price": round(item["price"], 2),
                "subtotal": round(item["subtotal"], 2),
            }
            for item in items
        ],
    }


def get_sales_summary(connection: sqlite3.Connection, day: date | None = None) -> dict:
    target_day = (day or date.today()).isoformat()

    today_totals = connection.execute(
        """
        SELECT
            COUNT(*) AS transaction_count,
            COALESCE(SUM(total_amount), 0) AS revenue
        FROM sales
        WHERE date(timestamp) = ?
        """,
        (target_day,),
    ).fetchone()

    today_units = connection.execute(
        """
        SELECT COALESCE(SUM(si.quantity), 0) AS units_sold
        FROM sales_items si
        JOIN sales s ON s.id = si.sale_id
        WHERE date(s.timestamp) = ?
        """,
        (target_day,),
    ).fetchone()

    most_sold_product = connection.execute(
        """
        SELECT
            p.name,
            COALESCE(SUM(si.quantity), 0) AS total_quantity
        FROM sales_items si
        JOIN products p ON p.id = si.product_id
        JOIN sales s ON s.id = si.sale_id
        WHERE date(s.timestamp) = ?
        GROUP BY p.id
        ORDER BY total_quantity DESC, p.name COLLATE NOCASE
        LIMIT 1
        """,
        (target_day,),
    ).fetchone()

    if most_sold_product is None:
        most_sold_product = connection.execute(
            """
            SELECT
                p.name,
                COALESCE(SUM(si.quantity), 0) AS total_quantity
            FROM sales_items si
            JOIN products p ON p.id = si.product_id
            GROUP BY p.id
            ORDER BY total_quantity DESC, p.name COLLATE NOCASE
            LIMIT 1
            """
        ).fetchone()

    return {
        "total_sales_today": today_units["units_sold"],
        "total_revenue": round(today_totals["revenue"], 2),
        "number_of_transactions": today_totals["transaction_count"],
        "most_sold_product": most_sold_product["name"] if most_sold_product else "No sales yet",
    }


def get_hourly_sales(connection: sqlite3.Connection, day: date | None = None) -> dict:
    target_day = (day or date.today()).isoformat()
    hourly_rows = connection.execute(
        """
        SELECT
            CAST(strftime('%H', timestamp) AS INTEGER) AS hour,
            COUNT(*) AS transaction_count,
            COALESCE(SUM(total_amount), 0) AS revenue
        FROM sales
        WHERE date(timestamp) = ?
        GROUP BY hour
        ORDER BY hour
        """,
        (target_day,),
    ).fetchall()

    revenue_map = {row["hour"]: round(row["revenue"], 2) for row in hourly_rows}
    transaction_map = {row["hour"]: row["transaction_count"] for row in hourly_rows}

    labels = [f"{hour:02d}:00" for hour in range(24)]
    return {
        "labels": labels,
        "revenue": [revenue_map.get(hour, 0) for hour in range(24)],
        "transactions": [transaction_map.get(hour, 0) for hour in range(24)],
    }


def get_recent_sales(connection: sqlite3.Connection, limit: int = 8):
    return connection.execute(
        """
        SELECT invoice_number, total_amount, timestamp
        FROM sales
        ORDER BY timestamp DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()


def build_bill_pdf(sale: dict, store_name: str) -> io.BytesIO:
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4
    y_position = height - 50

    pdf.setTitle(sale["invoice_number"])
    pdf.setFont("Helvetica-Bold", 18)
    pdf.drawString(40, y_position, store_name)

    y_position -= 24
    pdf.setFont("Helvetica", 10)
    pdf.drawString(40, y_position, f"Invoice Number: {sale['invoice_number']}")
    y_position -= 16
    pdf.drawString(40, y_position, f"Date & Time: {sale['timestamp']}")

    y_position -= 24
    pdf.line(40, y_position, width - 40, y_position)
    y_position -= 18

    pdf.setFont("Helvetica-Bold", 11)
    pdf.drawString(40, y_position, "Product")
    pdf.drawString(280, y_position, "Qty")
    pdf.drawString(340, y_position, "Price")
    pdf.drawRightString(width - 40, y_position, "Subtotal")
    y_position -= 12
    pdf.line(40, y_position, width - 40, y_position)
    y_position -= 18

    pdf.setFont("Helvetica", 10)
    for item in sale["items"]:
        if y_position < 90:
            pdf.showPage()
            y_position = height - 50
            pdf.setFont("Helvetica", 10)

        pdf.drawString(40, y_position, f"{item['name']} ({item['product_id']})")
        pdf.drawString(280, y_position, str(item["quantity"]))
        pdf.drawString(340, y_position, f"Rs. {item['price']:.2f}")
        pdf.drawRightString(width - 40, y_position, f"Rs. {item['subtotal']:.2f}")
        y_position -= 18

    y_position -= 8
    pdf.line(40, y_position, width - 40, y_position)
    y_position -= 22
    pdf.setFont("Helvetica-Bold", 12)
    pdf.drawRightString(width - 40, y_position, f"Total: Rs. {sale['total_amount']:.2f}")

    y_position -= 28
    pdf.setFont("Helvetica", 10)
    pdf.drawString(40, y_position, "Thank you for your purchase.")

    pdf.save()
    buffer.seek(0)
    return buffer
