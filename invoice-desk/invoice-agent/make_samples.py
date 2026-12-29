"""Creates the test invoices in samples/. Run once: python make_samples.py"""
import subprocess, tempfile, os
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4

def make(name, vendor, number, po, items, date="2026-12-15"):
    c = canvas.Canvas(f"samples/{name}.pdf", pagesize=A4, invariant=1)
    sub = sum(a for _, a in items); tax = round(sub * 0.18, 2)
    c.setFont("Helvetica-Bold", 20); c.drawString(50, 790, "TAX INVOICE")
    lines = [f"Vendor: {vendor}"] + ([f"Invoice No: {number}"] if number else []) + [f"Date: {date}"] + \
            ([f"PO Ref: {po}"] if po else []) + ["Bill To: Northwind Traders Pvt Ltd", ""] + \
            [f"Item: {d} - INR {a:,.2f}" for d, a in items] + \
            ["", f"Subtotal: INR {sub:,.2f}", f"GST: INR {tax:,.2f}", f"Total: INR {sub + tax:,.2f}"]
    c.setFont("Helvetica", 12)
    for i, line in enumerate(lines): c.drawString(50, 750 - i * 22, line)
    c.save()

acme, bright, cobalt = "Acme Office Supplies Pvt Ltd", "Brightline IT Services LLP", "Cobalt Facility Management Pvt Ltd"
make("1_clean_invoice", acme, "AC-2291", "PO-1001", [("Office chairs x6", 36000), ("Stationery", 9000)])
make("2_split_po_part_A", bright, "BL-101", "PO-1002", [("Milestone 1: design", 120000)])
make("3_split_po_part_B", bright, "BL-102", "PO-1002", [("Milestone 2: build", 80000)], "2026-12-20")
make("4_over_tolerance", cobalt, "CF-77", "PO-1003", [("Housekeeping December", 50000), ("Deep cleaning", 6000)])
make("6_missing_number", acme, None, "PO-1004", [("Printer cartridges", 18000)])
make("7_unknown_vendor", "Zenith Global Traders", "ZG-9", "PO-1001", [("Consulting", 45000)])
make("tmp_scan", acme, "AC-2310", "PO-1004", [("Printer cartridges", 18000)], "2026-12-18")

# 5: turn a page into a tilted, grainy image-only PDF (a "scan")
from PIL import Image, ImageChops
with tempfile.TemporaryDirectory() as d:
    subprocess.run(["pdftoppm", "-r", "110", "-png", "-singlefile", "samples/tmp_scan.pdf", f"{d}/p"], check=True)
    im = Image.open(f"{d}/p.png").convert("L").rotate(1.6, fillcolor=235, resample=Image.BICUBIC)
    ImageChops.multiply(im, Image.effect_noise(im.size, 14).point(lambda v: min(255, v + 110))).save(
        "samples/5_scanned_invoice.pdf", resolution=110)
os.remove("samples/tmp_scan.pdf")
