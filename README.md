# Smart QR-Based Inventory and Sales Management System

A complete Flask web application for inventory tracking, QR-based stock updates, QR-powered billing, dashboards, and PDF invoice generation.

## Tech Stack

- Python
- Flask
- SQLite
- OpenCV
- Pyzbar
- qrcode
- Bootstrap
- Chart.js
- ReportLab

## Features

- Add and manage products with category, price, stock, and low-stock thresholds
- Auto-generate QR codes for every product
- Download or print product QR labels
- Update stock by scanning QR images from a phone camera
- Sell products by scanning QR codes into a bill cart
- Generate printable bills and downloadable PDF invoices
- Auto-reduce stock after checkout
- Dashboard analytics for inventory, sales, hourly revenue, and expected stock requirements
- Flash messages and input validation for smoother error handling

## Project Structure

```text
project/
├── app.py
├── database.py
├── inventory.py
├── sales.py
├── qr_scanner.py
├── requirements.txt
├── README.md
├── templates/
│   ├── bill.html
│   ├── dashboard.html
│   ├── error.html
│   ├── index.html
│   ├── inventory.html
│   ├── layout.html
│   ├── qr_print.html
│   └── sales.html
└── static/
    ├── css/
    │   └── style.css
    ├── js/
    │   └── app.js
    └── qr_codes/
```

## Setup Instructions

1. Create and activate a virtual environment.

   Windows PowerShell:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

2. Install dependencies.

   ```powershell
   pip install -r requirements.txt
   ```

3. If QR decoding does not work on your system, install the ZBar runtime that `pyzbar` depends on.

## Run Instructions

1. Start the Flask app.

   ```powershell
   python app.py
   ```

2. Open the app in your browser:

   [http://127.0.0.1:5000](http://127.0.0.1:5000)

## How to Use

1. Open the Inventory page and add a product.
2. Download or print the generated QR label.
3. Use the Inventory page to add or reduce stock using a Product ID or QR image.
4. Open the Sales page to scan items into the bill cart.
5. Checkout with or without invoice generation.
6. Review analytics on the Dashboard page.

## Notes

- Product QR codes are saved in `static/qr_codes/`.
- The SQLite database file is created automatically as `inventory.db`.
- Mobile devices can use the camera directly through the file input with `capture="environment"` support.
