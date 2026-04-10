from __future__ import annotations

import math
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
import re

import qrcode

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
QR_CODES_DIR = STATIC_DIR / "qr_codes"


class InventoryError(ValueError):
    pass


def _require_text(value: str, field_name: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise InventoryError(f"{field_name} is required.")
    return cleaned


def _parse_price(value: str) -> float:
    try:
        price = float(value)
    except (TypeError, ValueError) as exc:
        raise InventoryError("Price must be a valid number.") from exc

    if price < 0:
        raise InventoryError("Price cannot be negative.")
    return round(price, 2)


def _parse_quantity(value: str, field_name: str) -> int:
    try:
        quantity = int(value)
    except (TypeError, ValueError) as exc:
        raise InventoryError(f"{field_name} must be a whole number.") from exc

    if quantity < 0:
        raise InventoryError(f"{field_name} cannot be negative.")
    return quantity


def _safe_filename(product_code: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", product_code)


def generate_qr_code(product_code: str) -> str:
    QR_CODES_DIR.mkdir(parents=True, exist_ok=True)
    file_name = f"{_safe_filename(product_code)}.png"
    relative_path = Path("qr_codes") / file_name
    absolute_path = STATIC_DIR / relative_path

    qr_image = qrcode.make(product_code)
    qr_image.save(absolute_path)
    return relative_path.as_posix()


def get_product_by_code(connection: sqlite3.Connection, product_code: str):
    return connection.execute(
        """
        SELECT *,
               CASE WHEN stock <= low_stock_threshold THEN 1 ELSE 0 END AS is_low_stock
        FROM products
        WHERE UPPER(product_id) = UPPER(?)
        """,
        (product_code.strip(),),
    ).fetchone()


def add_product(connection: sqlite3.Connection, form_data) -> sqlite3.Row:
    product_code = _require_text(str(form_data.get("product_id", "")).upper(), "Product ID")
    name = _require_text(str(form_data.get("name", "")), "Product Name")
    category = _require_text(str(form_data.get("category", "")), "Category")
    price = _parse_price(str(form_data.get("price", "")))
    stock = _parse_quantity(str(form_data.get("initial_stock", "")), "Initial Stock")
    low_stock_threshold = _parse_quantity(
        str(form_data.get("low_stock_threshold", "")),
        "Low Stock Threshold",
    )

    qr_code_path = generate_qr_code(product_code)

    try:
        connection.execute(
            """
            INSERT INTO products (
                product_id,
                name,
                category,
                price,
                stock,
                low_stock_threshold,
                qr_code_path
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                product_code,
                name,
                category,
                price,
                stock,
                low_stock_threshold,
                qr_code_path,
            ),
        )
        connection.commit()
    except sqlite3.IntegrityError as exc:
        raise InventoryError("A product with this Product ID already exists.") from exc

    product = get_product_by_code(connection, product_code)
    if product is None:
        raise InventoryError("Product was added, but could not be reloaded from the database.")
    return product


def list_products(connection: sqlite3.Connection):
    return connection.execute(
        """
        SELECT *,
               CASE WHEN stock <= low_stock_threshold THEN 1 ELSE 0 END AS is_low_stock
        FROM products
        ORDER BY
            CASE WHEN stock <= low_stock_threshold THEN 0 ELSE 1 END,
            name COLLATE NOCASE
        """
    ).fetchall()


def get_low_stock_products(connection: sqlite3.Connection):
    return connection.execute(
        """
        SELECT *,
               (low_stock_threshold - stock) AS shortage
        FROM products
        WHERE stock <= low_stock_threshold
        ORDER BY stock ASC, name COLLATE NOCASE
        """
    ).fetchall()


def update_stock_by_code(
    connection: sqlite3.Connection,
    product_code: str,
    quantity_value: str,
    mode: str,
) -> sqlite3.Row:
    product = get_product_by_code(connection, product_code)
    if product is None:
        raise InventoryError(f"Product with ID '{product_code}' was not found.")

    quantity = _parse_quantity(quantity_value, "Quantity")
    if quantity == 0:
        raise InventoryError("Quantity must be greater than zero.")

    if mode not in {"add", "remove"}:
        raise InventoryError("Invalid stock action selected.")

    delta = quantity if mode == "add" else -quantity
    updated_stock = product["stock"] + delta

    if updated_stock < 0:
        raise InventoryError(
            f"Cannot remove {quantity} units from {product['name']}. Only {product['stock']} in stock."
        )

    connection.execute(
        "UPDATE products SET stock = ? WHERE id = ?",
        (updated_stock, product["id"]),
    )
    connection.commit()

    refreshed_product = get_product_by_code(connection, product_code)
    if refreshed_product is None:
        raise InventoryError("Stock was updated, but the product could not be reloaded.")
    return refreshed_product


def get_expected_stock_requirements(
    connection: sqlite3.Connection,
    days: int = 7,
    lookback_days: int = 30,
):
    cutoff = (datetime.now() - timedelta(days=lookback_days)).strftime("%Y-%m-%d %H:%M:%S")
    rows = connection.execute(
        """
        SELECT
            p.id,
            p.product_id,
            p.name,
            p.category,
            p.stock,
            p.low_stock_threshold,
            p.price,
            COALESCE(SUM(CASE WHEN s.id IS NOT NULL THEN si.quantity ELSE 0 END), 0) AS sold_in_lookback
        FROM products p
        LEFT JOIN sales_items si
            ON si.product_id = p.id
        LEFT JOIN sales s
            ON s.id = si.sale_id
           AND s.timestamp >= ?
        GROUP BY p.id
        ORDER BY sold_in_lookback DESC, p.name COLLATE NOCASE
        """,
        (cutoff,),
    ).fetchall()

    requirements = []
    for row in rows:
        average_daily_sales = row["sold_in_lookback"] / lookback_days if lookback_days else 0
        predicted_quantity = math.ceil(average_daily_sales * days) if row["sold_in_lookback"] else 0
        units_to_procure = max(predicted_quantity - row["stock"], 0)

        requirements.append(
            {
                "id": row["id"],
                "product_id": row["product_id"],
                "name": row["name"],
                "category": row["category"],
                "stock": row["stock"],
                "price": row["price"],
                "predicted_quantity": predicted_quantity,
                "units_to_procure": units_to_procure,
                "average_daily_sales": round(average_daily_sales, 2),
                "coverage_days": round(row["stock"] / average_daily_sales, 1)
                if average_daily_sales
                else None,
                "is_priority": units_to_procure > 0 or row["stock"] <= row["low_stock_threshold"],
            }
        )

    requirements.sort(
        key=lambda item: (
            0 if item["is_priority"] else 1,
            -item["units_to_procure"],
            -item["predicted_quantity"],
            item["name"].lower(),
        )
    )
    return requirements


def get_inventory_summary(connection: sqlite3.Connection) -> dict:
    totals = connection.execute(
        """
        SELECT
            COUNT(*) AS total_products,
            COALESCE(SUM(CASE WHEN stock <= low_stock_threshold THEN 1 ELSE 0 END), 0) AS low_stock_products,
            COALESCE(SUM(stock * price), 0) AS total_inventory_value
        FROM products
        """
    ).fetchone()

    most_sold_category = connection.execute(
        """
        SELECT p.category, COALESCE(SUM(si.quantity), 0) AS total_quantity
        FROM products p
        JOIN sales_items si ON si.product_id = p.id
        GROUP BY p.category
        ORDER BY total_quantity DESC, p.category COLLATE NOCASE
        LIMIT 1
        """
    ).fetchone()

    category_breakdown = connection.execute(
        """
        SELECT
            category,
            COUNT(*) AS product_count,
            COALESCE(SUM(stock * price), 0) AS stock_value
        FROM products
        GROUP BY category
        ORDER BY stock_value DESC, category COLLATE NOCASE
        """
    ).fetchall()

    expected_requirements = get_expected_stock_requirements(connection)

    return {
        "total_products": totals["total_products"],
        "low_stock_products": totals["low_stock_products"],
        "total_inventory_value": round(totals["total_inventory_value"], 2),
        "most_sold_category": most_sold_category["category"] if most_sold_category else "No sales yet",
        "expected_stock_requirement_units": sum(
            item["predicted_quantity"] for item in expected_requirements
        ),
        "expected_procurement_units": sum(
            item["units_to_procure"] for item in expected_requirements
        ),
        "category_breakdown": [
            {
                "category": row["category"],
                "product_count": row["product_count"],
                "stock_value": round(row["stock_value"], 2),
            }
            for row in category_breakdown
        ],
    }
