
from orders.models import Order, RefundRequest
from .tracking_data import DELIVERY_DATA
from django.utils import timezone
from datetime import timedelta
from .rag import search_knowledge_base as rag_search


def get_order_details(order_id):
    try:
        order = Order.objects.get(id=order_id)
        return {
            "order_id": order.id,
            "product_name": order.product_name,
            "amount": str(order.amount),
            "status": order.status,
            "carrier": order.carrier,
            "tracking_number": order.tracking_number,
            "delivery_address": order.delivery,
            "ordered_on": order.created_at.strftime("%d %b %Y"),
            "days_since_order": (timezone.now() - order.created_at).days,
        }
    except Order.DoesNotExist:
        return {"error": f"Order #{order_id} not found."}


def get_refund_history(user_id):
    refunds = RefundRequest.objects.filter(
        user_id=user_id
    ).order_by("-created_at")

    history = []

    for refund in refunds:
        history.append({
            "order_id": refund.order.id,
            "product": refund.order.product_name,
            "reason": refund.reason,
            "status": refund.status,
            "requested_on": refund.created_at.strftime("%d %b %Y"),
        })

    return {
        "total_refund_requests": len(history),
        "history": history,
    }


def check_delivery_status(tracking_number, carrier):
    default_response = {
        "status": "Unknown",
        "last_location": "Tracking info unavailable",
        "last_update": "N/A",
        "estimated_delivery": "Contact carrier directly",
        "delay_reason": "No updates from carrier",
    }

    result = DELIVERY_DATA.get(tracking_number, default_response.copy())

    return {
        **result,
        "tracking_number": tracking_number,
        "carrier": carrier,
    }


def get_customer_risk_profile(user_id):
    refunds = RefundRequest.objects.filter(user_id=user_id)
    orders = Order.objects.filter(user_id=user_id)

    recent_refunds = refunds.filter(
        created_at__gte=timezone.now() - timedelta(days=90)
    ).count()

    denied = refunds.filter(status="denied").count()
    approved = refunds.filter(status="approved").count()
    pending = refunds.filter(status="pending").count()

    total_orders = orders.count()
    total_refunds = refunds.count()

    refund_to_order_ratio = (
        round(total_refunds / total_orders, 2)
        if total_orders > 0 else 0
    )

    return {
        "user_id": user_id,
        "total_orders": total_orders,
        "total_refund_requests": total_refunds,
        "refunds_last_90_days": recent_refunds,
        "denied_refunds": denied,
        "approved_refunds": approved,
        "pending_refunds": pending,
        "refund_to_order_ratio": refund_to_order_ratio,
    }


# FIX: Missing function imported by agents.py
def search_knowledge_base(query):
    """
    Basic knowledge base search for the AI support agent.
    """

    knowledge_base = {
        "refund": (
            "Customers can request a refund for eligible orders. "
            "Refund requests must be checked against the order and "
            "refund history. The support agent must not approve refunds "
            "without manager authorization."
        ),
        "return": (
            "Customers can request a return for eligible products. "
            "Check the order status and applicable return policy."
        ),
        "delivery": (
            "Customers can check delivery status using their tracking "
            "number and carrier information."
        ),
        "tracking": (
            "Tracking information depends on the latest carrier updates. "
            "If tracking information is unavailable, ask the customer "
            "to contact the carrier or escalate the case."
        ),
        "damaged": (
            "For damaged products, ask the customer for details and "
            "supporting photographs, then escalate the case to the "
            "support team."
        ),
        "cancel": (
            "Order cancellation depends on the current order status. "
            "Check the order before providing cancellation guidance."
        ),
        "payment": (
            "For payment issues, verify the order and payment status "
            "before providing assistance."
        ),
    }

    query = query.lower()
    results = []

    for keyword, information in knowledge_base.items():
        if keyword in query:
            results.append({
                "topic": keyword,
                "information": information,
            })

    if not results:
        return {
            "results": [],
            "message": "No matching knowledge base information found."
        }

    return {
        "results": results,
        "message": "Knowledge base information retrieved successfully."
    }
# wrapper function
def search_knowledge_base(query):
    result = rag_search(query)
    return {"result": result}