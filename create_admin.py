"""Create or reset an admin user.

Usage:  python create_admin.py <username> <password>
"""
import sys

from app import app
from minishop.db import db
from minishop.models import AdminUser

if len(sys.argv) != 3:
    sys.exit(__doc__)

username, password = sys.argv[1].strip(), sys.argv[2]
with app.app_context():
    user = AdminUser.query.filter_by(username=username).first()
    created = user is None
    if created:
        user = AdminUser(username=username, full_name=username.capitalize(), role="owner")
        db.session.add(user)
    user.set_password(password)
    db.session.commit()
    print(("Created" if created else "Updated"), "admin:", username)
