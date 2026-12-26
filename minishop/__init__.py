"""MiniShop application factory."""
import os
import secrets

from dotenv import load_dotenv
from flask import Flask, abort, request, session

load_dotenv()

from minishop.config import Config, ROOT_DIR  # noqa: E402
from minishop.db import db  # noqa: E402
from minishop.seed import seed_admin, seed_store_data  # noqa: E402
from minishop.views.admin import admin_bp  # noqa: E402
from minishop.views.public import get_cart, public_bp  # noqa: E402


def create_app(config_class=Config):
    app = Flask(
        __name__,
        template_folder=os.path.join(ROOT_DIR, "templates"),
        static_folder=os.path.join(ROOT_DIR, "static"),
    )
    app.config.from_object(config_class)
    db.init_app(app)
    app.register_blueprint(public_bp)
    app.register_blueprint(admin_bp)

    @app.before_request
    def check_form_token():
        if request.method == "POST":
            expected = session.get("form_token")
            submitted = request.form.get("form_token", "")
            if not expected or not secrets.compare_digest(expected.encode(), submitted.encode()):
                abort(400, description="This form expired. Reload the page and try again.")

    @app.context_processor
    def template_context():
        if "form_token" not in session:
            session["form_token"] = secrets.token_hex(24)
        return {
            "form_token": session["form_token"],
            "cart_count": sum(get_cart().values()),
        }

    with app.app_context():
        db.create_all()
        seed_admin()
        seed_store_data()

    return app
