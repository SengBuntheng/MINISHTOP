"""Send the store an order summary after checkout commits."""
import requests
from flask import current_app


def send_telegram_order_alert(order):
    token = current_app.config["TELEGRAM_BOT_TOKEN"]
    chat_id = current_app.config["TELEGRAM_CHAT_ID"]
    if not token or not chat_id:
        return False

    lines = [
        f"New MiniShop order {order.code}",
        f"Total: ${order.total_amount:.2f}",
        f"Customer: {order.customer_name}",
        f"Email: {order.customer_email}",
        f"Phone: {order.customer_phone}",
        f"Address: {order.shipping_address}",
    ]
    if order.khqr_demo:
        lines.insert(2, "KHQR simulation — no money received")
    if order.notes:
        lines.append(f"Delivery notes: {order.notes}")
    lines.extend(
        f"{item.quantity} × {item.product_name} — ${item.line_total:.2f}"
        for item in order.items[:10]
    )
    if len(order.items) > 10:
        lines.append(f"And {len(order.items) - 10} more product lines.")

    try:
        response = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": "\n".join(lines)},
            timeout=5,
        )
        if response.ok and response.json().get("ok") is True:
            return True
    except (requests.RequestException, ValueError):
        pass
    current_app.logger.warning("Telegram delivery failed for %s", order.code)
    return False
