"""Verify the exam flows with an isolated SQLite database and mocked Telegram."""
import unittest
from unittest.mock import patch

import requests

from minishop import create_app
from minishop.config import Config
from minishop.db import db
from minishop.models import AdminUser, LoginLog, Order, OrderLog, Product, ProductLog


class TestConfig(Config):
    TESTING = True
    SECRET_KEY = "test-session-key"
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    SESSION_COOKIE_SECURE = False
    ADMIN_USERNAME = "boss"
    ADMIN_PASSWORD = "test-password"
    SEED_SAMPLE_PRODUCTS = False
    TELEGRAM_BOT_TOKEN = "test-token"
    TELEGRAM_CHAT_ID = "123"


CHECKOUT = {
    "name": "Sok Dara", "email": "dara@example.com", "phone": "+855 12345678",
    "address": "123 Norodom Blvd, Phnom Penh", "notes": "Call before arrival",
}


class MiniShopTests(unittest.TestCase):
    @staticmethod
    def close_database(app):
        with app.app_context():
            db.session.remove()
            db.engine.dispose()

    def setUp(self):
        self.app = create_app(TestConfig)
        self.addCleanup(self.close_database, self.app)
        self.client = self.app.test_client()
        with self.app.app_context():
            db.session.add(Product(
                sku="MUG", name="Ceramic Mug", slug="ceramic-mug",
                description="Hand-glazed stoneware.", price=19.95, stock=5,
            ))
            db.session.commit()

    def post(self, path, data=None, client=None):
        client = client if client is not None else self.client
        with client.session_transaction() as state:
            fields = {"form_token": state["form_token"]}
        fields.update(data or {})
        return client.post(path, data=fields)

    def checkout_form(self, client=None):
        client = client if client is not None else self.client
        self.assertEqual(client.get("/checkout").status_code, 200)
        with client.session_transaction() as state:
            return dict(CHECKOUT, checkout_key=state["checkout_key"])

    def test_catalog_detail_and_cart(self):
        home = self.client.get("/").get_data(as_text=True)
        for value in ("Ceramic Mug", "$19.95", "Hand-glazed stoneware.", "View Detail", "Add to Cart"):
            self.assertIn(value, home)
        detail = self.client.get("/product/1").get_data(as_text=True)
        self.assertIn('name="quantity"', detail)
        self.assertEqual(self.client.get("/product/999").status_code, 404)
        self.post("/cart/add/1", {"quantity": "2"})
        self.assertIn(b"$39.90", self.client.get("/cart").data)
        self.post("/cart/update/1", {"quantity": "3"})
        self.assertIn(b"$59.85", self.client.get("/cart").data)
        self.post("/cart/update/1", {"quantity": "999"})
        self.assertIn(b"$59.85", self.client.get("/cart").data)
        self.post("/cart/remove/1")
        self.assertIn(b"Your cart is empty", self.client.get("/cart").data)
        self.assertEqual(self.client.get("/checkout").status_code, 302)

    def test_guest_order_with_two_products(self):
        with self.app.app_context():
            db.session.add(Product(
                sku="TEA", name="Green Tea", slug="green-tea",
                description="Loose leaf tea", price=5.25, stock=8,
            ))
            db.session.commit()
        self.client.get("/")
        self.post("/cart/add/1", {"quantity": "2"})
        self.post("/cart/add/2", {"quantity": "3"})
        cart = self.client.get("/cart").get_data(as_text=True)
        self.assertEqual(cart.count("Subtotal"), 2)
        for value in ("$39.90", "$15.75", "$55.65", "Checkout"):
            self.assertIn(value, cart)
        form = self.checkout_form()
        with patch("minishop.telegram.requests.post") as telegram:
            telegram.return_value.json.return_value = {"ok": True}
            response = self.post("/checkout", form)
        self.assertIn(b"$55.65", self.client.get(response.location).data)
        telegram.assert_called_once()
        message = telegram.call_args.kwargs["json"]["text"]
        for value in (*CHECKOUT.values(), "2 × Ceramic Mug", "3 × Green Tea", "$55.65"):
            self.assertIn(value, message)
        with self.app.app_context():
            order = Order.query.one()
            self.assertEqual(len(order.items), 2)
            self.assertEqual(order.total_amount, 55.65)

    def test_checkout_validates_and_saves_order_before_notification(self):
        self.client.get("/")
        self.post("/cart/add/1", {"quantity": "2"})
        form = self.checkout_form()
        result = self.post("/checkout", dict(form, email="bad"))
        self.assertEqual(result.status_code, 400)
        self.assertIn(b"Call before arrival", result.data)
        with self.app.app_context():
            self.assertEqual(Order.query.count(), 0)

        def telegram_request(*args, **kwargs):
            with self.app.app_context():
                order = Order.query.one()
                self.assertEqual(order.total_amount, 39.90)
                self.assertEqual(db.session.get(Product, 1).stock, 3)
            return telegram_response

        with patch("minishop.telegram.requests.post", side_effect=telegram_request) as telegram:
            telegram_response = unittest.mock.Mock(ok=True)
            telegram_response.json.return_value = {"ok": True}
            result = self.post("/checkout", form)
            telegram.assert_called_once()
            self.assertIn("test-token/sendMessage", telegram.call_args.args[0])
            self.assertIn("$39.90", telegram.call_args.kwargs["json"]["text"])

        self.assertEqual(result.status_code, 302)
        receipt = self.client.get(result.location).data
        with self.app.app_context():
            order = Order.query.one()
            self.assertTrue(order.telegram_notified)
            self.assertEqual(order.shipping_address, CHECKOUT["address"])
            self.assertEqual(order.items[0].quantity, 2)
            self.assertIn(order.code.encode(), receipt)
        self.assertIn(b"$39.90", receipt)
        self.assertEqual(self.app.test_client().get(result.location).status_code, 404)
        self.assertIn(b"Your cart is empty", self.client.get("/cart").data)

    def test_telegram_failure_and_checkout_replay(self):
        self.client.get("/")
        self.post("/cart/add/1", {"quantity": "5"})
        form = self.checkout_form()
        cookie = self.client.get_cookie("session").value
        replay = self.app.test_client()
        replay.set_cookie("session", cookie)
        with patch("minishop.telegram.requests.post", side_effect=requests.ConnectionError) as telegram:
            first = self.post("/checkout", form)
            second = self.post("/checkout", form, replay)
        self.assertEqual(first.location, second.location)
        telegram.assert_called_once()
        with self.app.app_context():
            self.assertFalse(Order.query.one().telegram_notified)
            self.assertEqual([log.event for log in OrderLog.query.order_by(OrderLog.id)],
                             ["placed", "telegram_failed"])
            self.assertEqual(db.session.get(Product, 1).stock, 0)

    def test_checkout_refuses_changed_stock_or_price(self):
        self.client.get("/")
        self.post("/cart/add/1", {"quantity": "5"})
        checkout = self.checkout_form()
        with self.app.app_context():
            product = db.session.get(Product, 1)
            product.price = 20
            db.session.commit()
        response = self.post("/checkout", checkout)
        self.assertEqual(response.location, "/checkout")
        checkout = self.checkout_form()
        with self.app.app_context():
            product = db.session.get(Product, 1)
            product.stock = 2
            db.session.commit()
        response = self.post("/checkout", checkout)
        self.assertEqual(response.location, "/cart")
        self.assertIn(b"Only 2 available", self.client.get("/cart").data)
        with self.app.app_context():
            self.assertEqual(Order.query.count(), 0)

    def test_customer_login_preserves_cart_and_prefills_checkout(self):
        self.assertIn(b"Create account", self.client.get("/register").data)
        self.post("/cart/add/1", {"quantity": "2"})
        credentials = {"email": "Dara@example.com", "password": "sample-password"}
        result = self.post("/register", dict(credentials, name="Dara"))
        self.assertEqual(result.location, "/cart")
        self.assertIn(b"$39.90", self.client.get("/cart").data)
        self.assertIn(b'dara@example.com', self.client.get("/checkout").data)
        self.assertEqual(self.client.get("/admin/products").location, "/admin/login")
        self.post("/logout")
        self.assertIn(b"Admin sign in", self.client.get("/login").data)
        self.assertIn(b"already registered", self.post("/register", dict(credentials, name="Dara")).data)
        self.assertIn(b"Invalid email", self.post("/login", dict(credentials, password="incorrect")).data)
        self.assertEqual(self.post("/login", credentials).location, "/")
        self.assertIn(b"Sign out", self.client.get("/").data)
        with self.app.app_context():
            self.assertEqual([log.event for log in LoginLog.query.order_by(LoginLog.id)],
                             ["registered", "logout", "login_failed", "login"])

    def test_admin_can_shop_and_return_to_products(self):
        self.client.get("/admin/login")
        self.post("/admin/login", {"username": "boss", "password": "test-password"})
        products = self.client.get("/admin/products").data
        self.assertIn(b'href="/product/1"', products)
        self.assertIn(b'action="/cart/add/1"', products)
        self.post("/cart/add/1", {"quantity": "1"})
        self.assertIn(b"$19.95", self.client.get("/cart").data)
        with patch("minishop.telegram.requests.post") as telegram:
            telegram.return_value.json.return_value = {"ok": True}
            response = self.post("/checkout", self.checkout_form())
        receipt = self.client.get(response.location).data
        self.assertIn(b"Back to products", receipt)
        self.assertIn(b"$19.95", receipt)
        self.assertEqual(self.client.get("/admin/products").status_code, 200)
        with self.app.app_context():
            self.assertEqual(Order.query.one().total_amount, 19.95)
            self.assertEqual(OrderLog.query.filter_by(event="placed").one().admin_id, 1)
            self.assertEqual(OrderLog.query.filter_by(event="telegram_sent").count(), 1)
            self.assertEqual(db.session.get(Product, 1).stock, 4)

    def test_admin_manages_products(self):
        self.assertEqual(self.client.get("/admin/products").status_code, 302)
        self.client.get("/admin/login")
        self.assertIn(b"Invalid username or password", self.post(
            "/admin/login", {"username": "boss", "password": "wrong"}
        ).data)
        self.post("/admin/login", {"username": "boss", "password": "test-password"})
        self.assertEqual(self.client.get("/admin/products").status_code, 200)
        self.assertEqual(self.client.get("/admin/products/new").status_code, 200)
        fields = {
            "name": "Desk lamp", "price": "15.99", "stock": "10",
            "description": "Adjustable task lighting.",
        }
        self.assertEqual(self.post("/admin/products/new", dict(fields, price="NaN")).status_code, 400)
        self.assertEqual(self.post("/admin/products/new", fields).status_code, 302)
        self.assertIn(b"Desk lamp", self.client.get("/").data)
        self.assertEqual(self.client.get("/admin/products/2/edit").status_code, 200)
        self.post("/admin/products/2/edit", dict(fields, name="Reading lamp"))
        self.assertIn(b"Reading lamp", self.client.get("/product/2").data)
        self.post("/admin/products/2/toggle")
        self.assertEqual(self.client.get("/product/2").status_code, 404)
        self.post("/admin/products/2/toggle")
        self.assertEqual(self.client.get("/product/2").status_code, 200)
        self.post("/admin/logout")
        self.assertEqual(self.client.get("/admin/products").status_code, 302)
        with self.app.app_context():
            self.assertTrue(AdminUser.query.one().check_password("test-password"))
            self.assertEqual([log.event for log in ProductLog.query.order_by(ProductLog.id)],
                             ["created", "edited", "hidden", "shown"])
            self.assertEqual([log.event for log in LoginLog.query.order_by(LoginLog.id)],
                             ["login_failed", "login", "logout"])

    def test_post_requires_form_token_and_health_check_works(self):
        self.assertEqual(self.client.post("/cart/add/1", data={"quantity": 1}).status_code, 400)
        self.assertEqual(self.client.get("/healthz").get_json(), {"status": "ok"})

    def test_fresh_store_serves_sample_products_and_stylesheet(self):
        class SampleConfig(TestConfig):
            SEED_SAMPLE_PRODUCTS = True

        sample_app = create_app(SampleConfig)
        self.addCleanup(self.close_database, sample_app)
        with sample_app.test_client() as client:
            self.assertIn(b"Low-Profile Mechanical Keyboard", client.get("/").data)
            with client.get("/static/shop.css") as stylesheet:
                self.assertEqual(stylesheet.status_code, 200)
                self.assertEqual(stylesheet.mimetype, "text/css")


if __name__ == "__main__":
    unittest.main()
