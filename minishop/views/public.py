"""Catalog, session cart, and guest checkout."""
import re
import secrets
from decimal import Decimal, ROUND_HALF_UP

from flask import (Blueprint, abort, current_app, flash, redirect, render_template, request,
                   session, url_for)
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from minishop.db import db
from minishop.models import (Category, Customer, KhqrDemo, LoginLog, Order,
                             OrderItem, OrderLog, Product)
from minishop.telegram import send_telegram_order_alert

public_bp = Blueprint("public", __name__)


def get_cart():
    return session.get("cart", {})


@public_bp.route("/login", methods=["GET", "POST"])
@public_bp.route("/register", methods=["GET", "POST"], endpoint="register")
def login():
    if session.get("customer_id") or session.get("admin_id"):
        return redirect(url_for("public.home"))

    registering = request.endpoint == "public.register"
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        name = request.form.get("name", "").strip()
        customer = None
        if len(email) > 120 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            flash("Enter a valid email address.", "error")
        elif registering:
            if not 1 <= len(name) <= 120:
                flash("Enter your full name.", "error")
            elif not 8 <= len(password) <= 128:
                flash("Use a password with 8 to 128 characters.", "error")
            else:
                customer = Customer(name=name, email=email)
                customer.set_password(password)
                db.session.add(customer)
                try:
                    db.session.flush()
                    db.session.add(LoginLog(account_type="customer", customer_id=customer.id, event="registered"))
                    db.session.commit()
                except IntegrityError:
                    db.session.rollback()
                    customer = None
                    flash("This email is already registered. Sign in to continue.", "error")
        else:
            customer = Customer.query.filter_by(email=email).first()
            if not customer or not customer.check_password(password):
                customer = None
                flash("Invalid email or password.", "error")

        if not registering:
            db.session.add(LoginLog(
                account_type="customer", customer_id=customer.id if customer else None,
                event="login" if customer else "login_failed",
            ))
            db.session.commit()

        if customer:
            cart = get_cart()
            session.clear()
            session["cart"] = cart
            session["customer_id"] = customer.id
            flash(f"Welcome, {customer.name}.", "success")
            return redirect(url_for("public.cart" if cart else "public.home"))

    return render_template("login.html", registering=registering)


@public_bp.post("/logout")
def logout():
    if session.get("customer_id"):
        db.session.add(LoginLog(
            account_type="customer", customer_id=session["customer_id"], event="logout",
        ))
        db.session.commit()
    session.clear()
    return redirect(url_for("public.home"))


def set_cart(items):
    session["cart"] = items
    session.pop("checkout_key", None)
    session.pop("checkout_total", None)


def cart_lines():
    items = get_cart()
    if not items:
        return [], Decimal("0.00")

    products = Product.query.filter(Product.id.in_(map(int, items))).order_by(Product.id)
    lines = []
    for product in products:
        quantity = items[str(product.id)]
        available = product.is_active and product.stock >= quantity
        unit_price = Decimal(str(product.price)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        lines.append({
            "product": product, "quantity": quantity, "available": available,
            "unit_price": unit_price, "subtotal": unit_price * quantity,
        })
    current_ids = {str(line["product"].id) for line in lines}
    if current_ids != items.keys():
        set_cart({key: quantity for key, quantity in items.items() if key in current_ids})
        flash("A product that is no longer sold was removed from your cart.", "error")

    return lines, sum((line["subtotal"] for line in lines), Decimal("0.00"))


@public_bp.get("/")
def home():
    search = request.args.get("q", "").strip()[:100]
    category = request.args.get("category", "")
    sort = request.args.get("sort", "featured")
    categories = Category.query.filter(
        Category.is_active, Category.products.any(Product.is_active)
    ).order_by(Category.sort_order).all()
    query = Product.query.filter_by(is_active=True)
    if category:
        query = query.filter(Product.category.has(slug=category))
    if search:
        query = query.filter(db.or_(
            Product.name.icontains(search, autoescape=True),
            Product.description.icontains(search, autoescape=True),
            Product.brand.icontains(search, autoescape=True),
        ))
    ordering = {
        "low": Product.price.asc(), "high": Product.price.desc(),
        "new": Product.id.desc(), "featured": Product.is_featured.desc(),
    }
    products = query.order_by(ordering.get(sort, ordering["featured"]), Product.id).all()
    return render_template("home.html", products=products, categories=categories,
                           search=search, category=category, sort=sort)


@public_bp.get("/product/<int:product_id>")
def detail(product_id):
    product = Product.query.filter_by(id=product_id, is_active=True).first_or_404()
    return render_template("detail.html", product=product)


@public_bp.get("/cart")
def cart():
    lines, total = cart_lines()
    can_checkout = bool(lines) and all(line["available"] for line in lines)
    return render_template("cart.html", lines=lines, total=total, can_checkout=can_checkout)


@public_bp.post("/cart/add/<int:product_id>", endpoint="cart_add")
@public_bp.post("/cart/update/<int:product_id>", endpoint="cart_update")
def cart_change(product_id):
    product = db.get_or_404(Product, product_id)
    items = dict(get_cart())
    key = str(product_id)
    adding = request.endpoint == "public.cart_add"
    quantity = request.form.get("quantity", type=int)
    if quantity is not None and adding:
        quantity += items.get(key, 0) if quantity > 0 else 0
    if not product.is_active or not quantity or not 1 <= quantity <= product.stock:
        flash("Enter a quantity within the available stock.", "error")
    elif adding and key not in items and len(items) >= 30:
        flash("Your cart can hold up to 30 different products.", "error")
    elif adding or key in items:
        items[key] = quantity
        set_cart(items)
    return redirect(url_for("public.cart"))


@public_bp.post("/cart/remove/<int:product_id>")
def cart_remove(product_id):
    items = dict(get_cart())
    items.pop(str(product_id), None)
    set_cart(items)
    return redirect(url_for("public.cart"))


def checkout_errors(form):
    errors = []
    if not 1 <= len(form["name"]) <= 120:
        errors.append("Enter a name of up to 120 characters.")
    if len(form["email"]) > 120 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", form["email"]):
        errors.append("Enter a valid email address.")
    if not re.fullmatch(r"[+() 0-9.-]{7,40}", form["phone"]) or len(re.sub(r"\D", "", form["phone"])) < 7:
        errors.append("Enter a valid phone number.")
    if not 1 <= len(form["address"]) <= 500:
        errors.append("Enter a delivery address of up to 500 characters.")
    if len(form["notes"]) > 500:
        errors.append("Keep delivery notes within 500 characters.")
    return errors


@public_bp.route("/checkout", methods=["GET", "POST"])
def checkout():
    order_code = session.get("checkout_key")
    if request.method == "POST" and order_code and request.form.get("checkout_key") == order_code:
        existing_order = Order.query.filter_by(order_number=order_code).first()
        if existing_order is not None:
            return show_receipt(existing_order)

    lines, total = cart_lines()
    if not lines or not all(line["available"] for line in lines):
        flash("Review the available quantities in your cart.", "error")
        return redirect(url_for("public.cart"))

    cart_total = str(total)
    if request.method == "GET":
        if session.get("checkout_total") != cart_total:
            session["checkout_key"] = "ORD-" + secrets.token_hex(12).upper()
            session["checkout_total"] = cart_total
        customer_id = session.get("customer_id")
        customer = db.session.get(Customer, customer_id) if customer_id else None
        form = {"name": customer.name, "email": customer.email} if customer else {}
        return render_template("checkout.html", lines=lines, total=total, form=form)

    if not order_code or request.form.get("checkout_key") != order_code or session.get("checkout_total") != cart_total:
        flash("Your cart changed. Review the order before placing it.", "error")
        return redirect(url_for("public.checkout"))

    form = {field: request.form.get(field, "").strip()
            for field in ("name", "email", "phone", "address", "notes")}
    errors = checkout_errors(form)
    method = request.form.get("payment_method", "offline")
    if method not in {"offline", "khqr_demo"}:
        errors.append("Choose a payment option.")
    if errors:
        for error in errors:
            flash(error, "error")
        return render_template("checkout.html", lines=lines, total=total, form=form), 400

    order = Order(
        order_number=order_code, customer_name=form["name"], customer_email=form["email"],
        customer_phone=form["phone"], shipping_address=form["address"], notes=form["notes"],
        subtotal=float(total), total_amount=float(total),
    )
    if method == "khqr_demo":
        order.khqr_demo = KhqrDemo()
    db.session.add(order)
    try:
        # Claim this checkout before changing stock. Replayed requests share the unique code.
        db.session.flush()
        db.session.add(OrderLog(
            order_id=order.id, event="placed", customer_id=session.get("customer_id"),
            admin_id=session.get("admin_id"),
        ))
        for line in lines:
            product = line["product"]
            quantity = line["quantity"]
            result = db.session.execute(
                db.update(Product)
                .where(Product.id == product.id, Product.is_active.is_(True),
                       Product.stock >= quantity, Product.price == product.price)
                .values(stock=Product.stock - quantity)
                .execution_options(synchronize_session=False)
            )
            if result.rowcount != 1:
                db.session.rollback()
                flash("A product changed while you were checking out. Review your cart.", "error")
                return redirect(url_for("public.cart"))
            order.items.append(OrderItem(
                product_id=product.id, product_sku=product.sku, product_name=product.name,
                unit_price=float(line["unit_price"]), quantity=quantity,
                line_total=float(line["subtotal"]),
            ))
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        order = Order.query.filter_by(order_number=order_code).first()
        if order is None:
            raise
    else:
        configured = current_app.config["TELEGRAM_BOT_TOKEN"] and current_app.config["TELEGRAM_CHAT_ID"]
        notified = send_telegram_order_alert(order)
        event = "telegram_sent" if notified else "telegram_failed"
        try:
            order.telegram_notified = notified
            db.session.add(OrderLog(
                order_id=order.id, event=event if configured else "telegram_skipped",
            ))
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            current_app.logger.warning("Could not record Telegram delivery for %s", order_code)

    return show_receipt(order)


def show_receipt(order):
    set_cart({})
    session["last_order_id"] = order.id
    return redirect(url_for("public.confirmation", order_id=order.id))


@public_bp.get("/confirmation/<int:order_id>")
def confirmation(order_id):
    if session.get("last_order_id") != order_id:
        abort(404)
    return render_template("confirmation.html", order=db.get_or_404(Order, order_id))


@public_bp.get("/healthz")
def healthz():
    try:
        db.session.execute(db.text("SELECT 1"))
    except SQLAlchemyError:
        return {"status": "error"}, 503
    return {"status": "ok"}
