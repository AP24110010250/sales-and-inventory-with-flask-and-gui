from __future__ import annotations

import os
from pathlib import Path

from flask import (
    Flask,
    abort,
    flash,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)

from database import close_db, get_db, initialize_database
from inventory import (
    InventoryError,
    add_product,
    get_expected_stock_requirements,
    get_inventory_summary,
    get_low_stock_products,
    get_product_by_code,
    list_products,
    update_stock_by_code,
)
from qr_scanner import QRScanError, decode_qr_from_upload
from sales import (
    SalesError,
    add_product_to_cart,
    build_bill_pdf,
    calculate_cart_total,
    finalize_sale,
    get_hourly_sales,
    get_recent_sales,
    get_sale_by_invoice,
    get_sales_summary,
    remove_product_from_cart,
)

BASE_DIR = Path(__file__).resolve().parent

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "smart-inventory-secret-key")
app.config["STORE_NAME"] = os.environ.get("STORE_NAME", "Smart Inventory Store")

initialize_database()
app.teardown_appcontext(close_db)


@app.template_filter("currency")
def currency_filter(value) -> str:
    return f"Rs. {float(value):,.2f}"


@app.context_processor
def inject_shared_values() -> dict:
    cart = session.get("cart", [])
    return {
        "cart_item_count": sum(item["quantity"] for item in cart),
        "store_name": app.config["STORE_NAME"],
    }


def get_cart() -> list[dict]:
    return session.get("cart", [])


def save_cart(cart: list[dict]) -> None:
    session["cart"] = cart
    session.modified = True


def clear_cart() -> None:
    session.pop("cart", None)
    session.modified = True


def resolve_product_code(form_key: str = "product_id", file_key: str = "qr_image") -> str:
    manual_code = request.form.get(form_key, "").strip()
    if manual_code:
        return manual_code.upper()

    uploaded_file = request.files.get(file_key)
    return decode_qr_from_upload(uploaded_file).upper()


@app.get("/")
def index():
    db = get_db()
    return render_template(
        "index.html",
        inventory_summary=get_inventory_summary(db),
        sales_summary=get_sales_summary(db),
        recent_sales=get_recent_sales(db, limit=5),
    )


@app.get("/dashboard")
def dashboard():
    db = get_db()
    inventory_summary = get_inventory_summary(db)
    sales_summary = get_sales_summary(db)
    expected_requirements = get_expected_stock_requirements(db)
    hourly_sales = get_hourly_sales(db)

    return render_template(
        "dashboard.html",
        inventory_summary=inventory_summary,
        sales_summary=sales_summary,
        low_stock_products=get_low_stock_products(db),
        expected_requirements=expected_requirements[:10],
        hourly_sales=hourly_sales,
    )


@app.get("/inventory")
def inventory_page():
    db = get_db()
    return render_template(
        "inventory.html",
        products=list_products(db),
        expected_requirements=get_expected_stock_requirements(db),
    )


@app.post("/inventory/add")
def create_product():
    db = get_db()
    try:
        product = add_product(db, request.form)
    except InventoryError as exc:
        flash(str(exc), "danger")
    else:
        flash(
            f"{product['name']} was added successfully and its QR code is ready for download.",
            "success",
        )
    return redirect(url_for("inventory_page"))


@app.post("/inventory/stock/update")
def update_inventory_stock():
    db = get_db()
    try:
        product_code = resolve_product_code()
        updated_product = update_stock_by_code(
            db,
            product_code,
            request.form.get("quantity", "1"),
            request.form.get("mode", "add"),
        )
    except (InventoryError, QRScanError) as exc:
        flash(str(exc), "danger")
    else:
        flash(
            f"Stock updated. {updated_product['name']} now has {updated_product['stock']} unit(s).",
            "success",
        )
    return redirect(url_for("inventory_page"))


@app.get("/inventory/qr/<product_code>/download")
def download_qr(product_code: str):
    db = get_db()
    product = get_product_by_code(db, product_code)
    if product is None:
        abort(404)

    qr_path = BASE_DIR / "static" / product["qr_code_path"]
    return send_file(
        qr_path,
        as_attachment=True,
        download_name=f"{product['product_id']}.png",
        mimetype="image/png",
    )


@app.get("/inventory/qr/<product_code>/print")
def print_qr(product_code: str):
    db = get_db()
    product = get_product_by_code(db, product_code)
    if product is None:
        abort(404)
    return render_template("qr_print.html", product=product)


@app.get("/sales")
def sales_page():
    db = get_db()
    cart = get_cart()
    return render_template(
        "sales.html",
        products=list_products(db),
        cart=cart,
        cart_total=calculate_cart_total(cart),
        sales_summary=get_sales_summary(db),
        recent_sales=get_recent_sales(db, limit=10),
    )


@app.post("/sales/cart/add")
def add_to_cart():
    db = get_db()
    cart = get_cart()

    try:
        product_code = resolve_product_code()
        product = get_product_by_code(db, product_code)
        if product is None:
            raise SalesError(f"Product with ID '{product_code}' was not found.")

        save_cart(add_product_to_cart(cart, product, request.form.get("quantity", "1")))
    except (SalesError, QRScanError) as exc:
        flash(str(exc), "danger")
    else:
        flash(f"{product['name']} added to the bill cart.", "success")

    return redirect(url_for("sales_page"))


@app.post("/sales/cart/remove/<product_code>")
def remove_from_cart(product_code: str):
    save_cart(remove_product_from_cart(get_cart(), product_code))
    flash(f"Removed {product_code} from the current bill.", "info")
    return redirect(url_for("sales_page"))


@app.post("/sales/cart/clear")
def empty_cart():
    clear_cart()
    flash("The current bill cart has been cleared.", "info")
    return redirect(url_for("sales_page"))


@app.post("/sales/checkout")
def checkout():
    db = get_db()
    cart = get_cart()
    bill_action = request.form.get("bill_action", "none")

    try:
        sale = finalize_sale(db, cart)
    except SalesError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("sales_page"))

    clear_cart()
    flash(f"Checkout completed successfully. Invoice {sale['invoice_number']} saved.", "success")

    if bill_action == "view":
        return redirect(url_for("view_bill", invoice_number=sale["invoice_number"]))
    if bill_action == "pdf":
        return redirect(url_for("download_bill_pdf", invoice_number=sale["invoice_number"]))
    return redirect(url_for("sales_page"))


@app.get("/sales/bill/<invoice_number>")
def view_bill(invoice_number: str):
    db = get_db()
    sale = get_sale_by_invoice(db, invoice_number)
    if sale is None:
        abort(404)
    return render_template("bill.html", sale=sale)


@app.get("/sales/bill/<invoice_number>/pdf")
def download_bill_pdf(invoice_number: str):
    db = get_db()
    sale = get_sale_by_invoice(db, invoice_number)
    if sale is None:
        abort(404)

    pdf_buffer = build_bill_pdf(sale, app.config["STORE_NAME"])
    return send_file(
        pdf_buffer,
        as_attachment=True,
        download_name=f"{invoice_number}.pdf",
        mimetype="application/pdf",
    )


@app.errorhandler(404)
def not_found(_error):
    return (
        render_template(
            "error.html",
            title="Page not found",
            message="The page you requested does not exist.",
        ),
        404,
    )


@app.errorhandler(500)
def server_error(_error):
    return (
        render_template(
            "error.html",
            title="Server error",
            message="Something went wrong while processing your request.",
        ),
        500,
    )


if __name__ == "__main__":
    app.run(debug=True)
