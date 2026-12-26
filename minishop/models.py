"""Database models for the catalog, accounts, and checkout."""
import re
from datetime import datetime, timezone

from werkzeug.security import check_password_hash, generate_password_hash

from minishop.db import db


def utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def slugify(value: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (value or "").lower()).strip("-")
    return s or "item"


class PasswordMixin:
    password_hash = db.Column(db.String(255), nullable=False)

    def set_password(self, password: str):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)


class Customer(PasswordMixin, db.Model):
    __tablename__ = "customers"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)


class AdminUser(PasswordMixin, db.Model):
    __tablename__ = "admin_users"
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False, index=True)
    full_name = db.Column(db.String(120), nullable=False, default="Store Administrator")
    role = db.Column(db.String(40), nullable=False, default="owner")
    last_login_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)


class Category(db.Model):
    __tablename__ = "categories"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), unique=True, nullable=False)
    slug = db.Column(db.String(90), unique=True, nullable=False, index=True)
    description = db.Column(db.String(255), default="")
    sort_order = db.Column(db.Integer, nullable=False, default=0)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    products = db.relationship("Product", back_populates="category", lazy="select")


class Product(db.Model):
    __tablename__ = "products"
    id = db.Column(db.Integer, primary_key=True)
    category_id = db.Column(db.Integer, db.ForeignKey("categories.id"), nullable=True, index=True)
    sku = db.Column(db.String(40), unique=True, nullable=False, index=True)
    name = db.Column(db.String(140), nullable=False)
    slug = db.Column(db.String(160), nullable=False, index=True)
    brand = db.Column(db.String(80), default="MiniShop")
    short_description = db.Column(db.String(240), default="")
    description = db.Column(db.Text, default="")
    price = db.Column(db.Float, nullable=False)
    stock = db.Column(db.Integer, nullable=False, default=0)
    image_url = db.Column(db.String(500), default="")
    is_featured = db.Column(db.Boolean, nullable=False, default=False)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)
    updated_at = db.Column(db.DateTime, nullable=False, default=utc_now, onupdate=utc_now)

    category = db.relationship("Category", back_populates="products")


class Order(db.Model):
    __tablename__ = "orders"
    id = db.Column(db.Integer, primary_key=True)
    order_number = db.Column(db.String(28), unique=True, nullable=True, index=True)
    customer_name = db.Column(db.String(120), nullable=False)
    customer_email = db.Column(db.String(120), nullable=False, index=True)
    customer_phone = db.Column(db.String(40), nullable=False)
    city = db.Column(db.String(80), nullable=False, default="Phnom Penh")
    shipping_address = db.Column(db.Text, nullable=False)
    notes = db.Column(db.Text, default="")

    # Existing databases require values for the delivery and discount columns.
    shipping_fee = db.Column(db.Float, nullable=False, default=0.0)
    subtotal = db.Column(db.Float, nullable=False, default=0.0)
    discount_amount = db.Column(db.Float, nullable=False, default=0.0)
    total_amount = db.Column(db.Float, nullable=False, default=0.0)

    status = db.Column(db.String(20), nullable=False, default="pending", index=True)
    telegram_notified = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)
    updated_at = db.Column(db.DateTime, nullable=False, default=utc_now, onupdate=utc_now)

    items = db.relationship("OrderItem", back_populates="order", cascade="all, delete-orphan")

    @property
    def code(self) -> str:
        return self.order_number or f"ORD-{self.id:04d}"

    khqr_demo = db.relationship("KhqrDemo", uselist=False, cascade="all, delete-orphan")


class KhqrDemo(db.Model):
    __tablename__ = "khqr_demos"
    order_id = db.Column(db.Integer, db.ForeignKey("orders.id"), primary_key=True)
    simulated_at = db.Column(db.DateTime, nullable=False, default=utc_now)


class OrderItem(db.Model):
    __tablename__ = "order_items"
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("orders.id"), nullable=False, index=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), nullable=True)
    product_sku = db.Column(db.String(40), default="")
    product_name = db.Column(db.String(140), nullable=False)
    unit_price = db.Column(db.Float, nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    line_total = db.Column(db.Float, nullable=False)

    order = db.relationship("Order", back_populates="items")


class EventLog:
    id = db.Column(db.Integer, primary_key=True)
    event = db.Column(db.String(32), nullable=False)
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False, index=True)


class LoginLog(EventLog, db.Model):
    __tablename__ = "login_logs"
    account_type = db.Column(db.String(12), nullable=False)
    admin_id = db.Column(db.Integer, db.ForeignKey("admin_users.id"), index=True)
    customer_id = db.Column(db.Integer, db.ForeignKey("customers.id"), index=True)


class ProductLog(EventLog, db.Model):
    __tablename__ = "product_logs"
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), nullable=False, index=True)
    admin_id = db.Column(db.Integer, db.ForeignKey("admin_users.id"), nullable=False)
    stock = db.Column(db.Integer, nullable=False)
    price = db.Column(db.Numeric(12, 2), nullable=False)


class OrderLog(EventLog, db.Model):
    __tablename__ = "order_logs"
    order_id = db.Column(db.Integer, db.ForeignKey("orders.id"), nullable=False, index=True)
    admin_id = db.Column(db.Integer, db.ForeignKey("admin_users.id"))
    customer_id = db.Column(db.Integer, db.ForeignKey("customers.id"))
