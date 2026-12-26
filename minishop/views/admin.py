"""Sign in and manage products."""
from decimal import Decimal, InvalidOperation
from functools import wraps
from urllib.parse import urlsplit
from uuid import uuid4

from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from minishop.db import db
from minishop.models import AdminUser, LoginLog, Product, ProductLog, slugify, utc_now

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("admin_id"):
            return redirect(url_for("admin.login"))
        return view(*args, **kwargs)

    return wrapped


@admin_bp.route("/login", methods=["GET", "POST"])
def login():
    if session.get("admin_id"):
        return redirect(url_for("admin.products"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = AdminUser.query.filter_by(username=username).first()
        if user and user.check_password(password):
            user.last_login_at = utc_now()
            db.session.add(LoginLog(account_type="admin", admin_id=user.id, event="login"))
            db.session.commit()
            session.clear()
            session["admin_id"] = user.id
            return redirect(url_for("admin.products"))
        db.session.add(LoginLog(account_type="admin", event="login_failed"))
        db.session.commit()
        flash("Invalid username or password.", "error")
    return render_template("admin/login.html")


@admin_bp.post("/logout")
def logout():
    if session.get("admin_id"):
        db.session.add(LoginLog(account_type="admin", admin_id=session["admin_id"], event="logout"))
        db.session.commit()
    session.clear()
    return redirect(url_for("public.home"))


@admin_bp.get("")
@admin_bp.get("/")
@admin_bp.get("/products")
@admin_required
def products():
    products = Product.query.order_by(Product.id.desc()).all()
    return render_template("admin/products.html", products=products)


def log_product(product, event):
    db.session.flush()
    db.session.add(ProductLog(
        product_id=product.id, admin_id=session["admin_id"], event=event,
        stock=product.stock, price=product.price,
    ))


def valid_image_url(value):
    if not value or value.startswith("/static/uploads/"):
        return True
    try:
        url = urlsplit(value)
        return url.scheme in {"http", "https"} and bool(url.hostname)
    except ValueError:
        return False


@admin_bp.route("/products/new", methods=["GET", "POST"])
@admin_bp.route("/products/<int:product_id>/edit", methods=["GET", "POST"])
@admin_required
def product_form(product_id=None):
    product = db.get_or_404(Product, product_id) if product_id is not None else Product()
    if request.method == "GET":
        return render_template("admin/product_form.html", form=product, editing=product_id is not None)

    fields = ("name", "description", "price", "stock", "image_url")
    form = {field: request.form.get(field, "").strip() for field in fields}
    errors = []
    if not 1 <= len(form["name"]) <= 140:
        errors.append("Enter a product name of up to 140 characters.")
    if not 1 <= len(form["description"]) <= 4000:
        errors.append("Enter a description of up to 4,000 characters.")
    try:
        price = Decimal(form["price"])
        if not price.is_finite() or not 0 <= price <= 999999 or price != round(price, 2):
            raise ValueError
    except (InvalidOperation, ValueError):
        errors.append("Enter a price from 0 to 999,999 with up to two decimal places.")
    stock = request.form.get("stock", type=int)
    if stock is None or not 0 <= stock <= 999999:
        errors.append("Enter a whole stock quantity from 0 to 999,999.")
    if len(form["image_url"]) > 500 or not valid_image_url(form["image_url"]):
        errors.append("Enter a valid HTTP or HTTPS image URL.")

    if errors:
        for error in errors:
            flash(error, "error")
        return render_template("admin/product_form.html", form=form, editing=product_id is not None), 400

    if product_id is None:
        product.sku = "SKU-" + uuid4().hex.upper()
        db.session.add(product)
    product.name = form["name"]
    product.slug = slugify(product.name)
    product.description = form["description"]
    product.short_description = ""
    product.price = float(price)
    product.stock = stock
    product.image_url = form["image_url"]
    log_product(product, "created" if product_id is None else "edited")
    db.session.commit()
    flash("Product saved.", "success")
    return redirect(url_for("admin.products"))


@admin_bp.post("/products/<int:product_id>/toggle")
@admin_required
def product_toggle(product_id):
    product = db.get_or_404(Product, product_id)
    product.is_active = not product.is_active
    log_product(product, "shown" if product.is_active else "hidden")
    db.session.commit()
    return redirect(url_for("admin.products"))
