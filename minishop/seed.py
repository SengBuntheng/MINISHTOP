"""Initial admin and sample catalog."""
from flask import current_app

from sqlalchemy.exc import IntegrityError

from minishop.db import db
from minishop.models import AdminUser, Category, Product, slugify

SEED_CATEGORIES = (
    ("Desk & Office", "desk-office", "Ergonomic tools and desk accessories for daily productivity.", 1),
    ("Audio & Tech", "audio-tech", "Clean sound gear, chargers, and everyday electronics.", 2),
    ("Home & Living", "home-living", "Minimal homeware, lighting, and drinkware.", 3),
    ("Carry & Travel", "carry-travel", "Durable packs, sleeves, and organizers for commuting.", 4),
)

SEED_PRODUCTS = (
    # (sku, category_slug, brand, name, short_desc, full_desc, price, stock, featured, img)
    (
        "SKU-DO-101", "desk-office", "Keychron", "Low-Profile Mechanical Keyboard",
        "Slim aluminum wireless keyboard with tactile switches.",
        "Ultra-slim 75% anodized aluminum mechanical keyboard featuring dual Bluetooth 5.1 & USB-C connectivity, tactile switches, and shine-through keycaps.",
        98.00, 18, True,
        "https://images.unsplash.com/photo-1587829741301-dc798b83add3?auto=format&fit=crop&w=900&q=80",
    ),
    (
        "SKU-DO-102", "desk-office", "Grovemade", "Solid Oak Monitor Riser",
        "Ergonomic desktop shelf with storage space underneath.",
        "Hand-sanded natural oak monitor stand that elevates your screen to eye level while keeping notebooks, pens, and peripherals neatly tucked below.",
        72.00, 12, True,
        "https://images.unsplash.com/photo-1593642632559-0c6d3fc62b89?auto=format&fit=crop&w=900&q=80",
    ),
    (
        "SKU-DO-103", "desk-office", "LogiCraft", "Precision Wireless Mouse",
        "Quiet-click ergonomic mouse with magnetic scroll wheel.",
        "Sculpted for all-day comfort with electromagnetic fast scrolling, 8000 DPI sensor tracking on glass, and 70-day USB-C rechargeable battery.",
        64.00, 25, False,
        "https://images.unsplash.com/photo-1527864550417-7fd91fc51a46?auto=format&fit=crop&w=900&q=80",
    ),
    (
        "SKU-AT-201", "audio-tech", "SennSound", "Active Noise-Cancelling Headphones",
        "Studio-grade over-ear wireless headphones with 35h battery.",
        "Balanced acoustic drivers paired with adaptive hybrid noise cancellation, memory-foam ear cushions, multipoint pairing, and travel case.",
        129.00, 15, True,
        "https://images.unsplash.com/photo-1505740420928-5e560c06d30e?auto=format&fit=crop&w=900&q=80",
    ),
    (
        "SKU-AT-202", "audio-tech", "AnkerPro", "GaN 65W Dual USB-C Charger",
        "Pocket-sized fast charger for laptops, tablets, and phones.",
        "Gallium Nitride compact wall charger delivering 65W Power Delivery across two USB-C ports and one USB-A port with foldable prongs.",
        34.00, 40, False,
        "https://images.unsplash.com/photo-1583863788434-e58a36330cf0?auto=format&fit=crop&w=900&q=80",
    ),
    (
        "SKU-AT-203", "audio-tech", "NordTime", "Minimal Sapphire Smart Watch",
        "AMOLED health & activity watch with 10-day battery life.",
        "Stainless-steel case with scratch-resistant sapphire crystal, heart-rate & sleep monitoring, built-in GPS, and 5ATM water resistance.",
        145.00, 9, True,
        "https://images.unsplash.com/photo-1523275335684-37898b6baf30?auto=format&fit=crop&w=900&q=80",
    ),
    (
        "SKU-AT-204", "audio-tech", "SonosLite", "Woven Fabric Bluetooth Speaker",
        "360-degree portable room speaker with IP67 weatherproofing.",
        "Rich bass and clear vocals wrapped in acoustic fabric. Dustproof, waterproof, and ready for 14 hours of playback on a single charge.",
        58.00, 0, False,
        "https://images.unsplash.com/photo-1608043152269-423dbba4e7e1?auto=format&fit=crop&w=900&q=80",
    ),
    (
        "SKU-HL-301", "home-living", "Fellow", "Insulated Matte Ceramic Tumbler",
        "Double-wall 350ml ceramic-coated travel mug.",
        "Keeps coffee hot for 12 hours or iced drinks cold for 24 hours with a true-taste ceramic interior coating that never retains metallic odors.",
        26.00, 35, False,
        "https://images.unsplash.com/photo-1514228742587-6b1558fcca3d?auto=format&fit=crop&w=900&q=80",
    ),
    (
        "SKU-HL-302", "home-living", "Lumina", " Warm Dimmable Architect Lamp",
        "Touch-dimming LED desk lamp with color temperature control.",
        "Flicker-free high-CRI LED task light with three warmth modes (2700K–5000K), weighted metal base, and articulated arm.",
        49.00, 4, False,
        "https://images.unsplash.com/photo-1507473885765-e6ed057f782c?auto=format&fit=crop&w=900&q=80",
    ),
    (
        "SKU-CT-401", "carry-travel", "Bellroy", "Weatherproof Commuter Backpack 22L",
        "Recycled ripstop daypack with padded 16-inch laptop compartment.",
        "Streamlined daily backpack featuring water-resistant YKK AquaGuard zippers, quick-access sunglasses pocket, and breathable contoured back panel.",
        84.00, 14, True,
        "https://images.unsplash.com/photo-1553062407-98eeb64c6a62?auto=format&fit=crop&w=900&q=80",
    ),
    (
        "SKU-CT-402", "carry-travel", "PeakGear", "Tech Cable & Charger Pouch",
        "Origami-style organizer for cables, power banks, and adapters.",
        "Clamshell zip tech pouch with elastic cable loops, magnetic slip pockets, and weatherproof nylon shell that stands upright on your desk.",
        29.00, 30, False,
        "https://images.unsplash.com/photo-1622560480605-d83c853bc5c3?auto=format&fit=crop&w=900&q=80",
    ),
)

def seed_admin():
    password = current_app.config["ADMIN_PASSWORD"]
    if AdminUser.query.first():
        return
    if not password:
        if current_app.config["ON_RENDER"]:
            raise RuntimeError("Set ADMIN_PASSWORD to create the first Render admin.")
        return
    user = AdminUser(username=current_app.config["ADMIN_USERNAME"])
    user.set_password(password)
    db.session.add(user)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        if not AdminUser.query.first():
            raise


def seed_store_data():
    if not current_app.config["SEED_SAMPLE_PRODUCTS"] or Category.query.first() or Product.query.first():
        return

    categories = {
        slug: Category(name=name, slug=slug, description=description, sort_order=order)
        for name, slug, description, order in SEED_CATEGORIES
    }
    db.session.add_all(categories.values())
    for sku, category, brand, name, summary, description, price, stock, featured, image in SEED_PRODUCTS:
        db.session.add(Product(
            category=categories[category], sku=sku, name=name.strip(), slug=slugify(name),
            brand=brand, short_description=summary, description=description,
            price=price, stock=stock, is_featured=featured, image_url=image,
        ))
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        if not Product.query.first():
            raise
