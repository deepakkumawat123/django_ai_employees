
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib import messages
from django.utils import timezone
from django.db import transaction
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth import login
from .models import Order, RefundRequest
from support.models import Conversation


@login_required
def orders_list(request):
    orders = Order.objects.filter(user=request.user)

    return render(request, 'orders_list.html', {
        'orders': orders,
    })


@login_required
def order_detail(request, order_id):
    order = get_object_or_404(
        Order,
        id=order_id,
        user=request.user
    )

    refunds = RefundRequest.objects.filter(
        order=order
    ).order_by("-created_at")

    can_request_refund = (
        order.status == "delivered"
        and not refunds.filter(
            status__in=["pending", "approved", "processing", "processed"]
        ).exists()
    )

    try:
        conversation = Conversation.objects.get(
            user=request.user,
            order=order
        )
        previous_messages = conversation.messages.order_by(
            "created_at"
        )
    except Conversation.DoesNotExist:
        conversation = None
        previous_messages = []

    context = {
        'order': order,
        'refunds': refunds,
        'conversation': conversation,
        'previous_messages': previous_messages,
        'can_request_refund': can_request_refund,
    }

    return render(request, 'order_detail.html', context)


@login_required
def request_refund(request, order_id):
    order = get_object_or_404(
        Order,
        id=order_id,
        user=request.user
    )

    if request.method == "POST":
        reason = request.POST.get("reason", "").strip()

        if order.status != "delivered":
            messages.error(
                request,
                "Only delivered orders can be refunded."
            )

        elif not reason:
            messages.error(
                request,
                "Please enter a refund reason."
            )

        elif RefundRequest.objects.filter(
            order=order,
            status__in=["pending", "approved", "processing", "processed"]
        ).exists():
            messages.error(
                request,
                "An active refund request already exists."
            )

        else:
            RefundRequest.objects.create(
                order=order,
                user=request.user,
                reason=reason
            )

            messages.success(
                request,
                "Your refund request has been submitted successfully."
            )

    return redirect("order_detail", order_id=order.id)


@login_required
def dashboard(request):
    return render(request, 'main_dashboard.html')


@staff_member_required
def refund_dashboard(request):

    refunds = RefundRequest.objects.select_related(
        "order",
        "user"
    ).order_by("-created_at", "-id")

    context = {
        "refunds": refunds,
        "total_refunds": refunds.count(),
        "pending_refunds": refunds.filter(status="pending").count(),
        "approved_refunds": refunds.filter(status="approved").count(),
        "processing_refunds": refunds.filter(status="processing").count(),
        "rejected_refunds": refunds.filter(status="rejected").count(),
        "processed_refunds": refunds.filter(status="processed").count(),
    }

    return render(
        request,
        "refund_dashboard.html",
        context
    )


@staff_member_required
def update_refund_status(request, refund_id):

    if request.method != "POST":
        return redirect("refund_dashboard")

    with transaction.atomic():

        refund = get_object_or_404(
            RefundRequest.objects.select_for_update(),
            id=refund_id
        )

        new_status = request.POST.get("status")

        if refund.status != "pending":
            messages.warning(
                request,
                f"Refund #{refund.id} is not pending."
            )

        elif new_status == "rejected":
            refund.status = "rejected"
            refund.save(update_fields=["status"])

            messages.success(
                request,
                f"Refund #{refund.id} has been rejected."
            )

        elif new_status == "approved":

            refund.status = "processing"
            refund.save(update_fields=["status"])

            # Simulated automatic refund processing.
            # No actual payment or money transfer occurs.

            refund.status = "processed"
            refund.processed_at = timezone.now()

            refund.save(
                update_fields=["status", "processed_at"]
            )

            messages.success(
                request,
                f"Refund #{refund.id} has been approved and simulated processing is complete."
            )

        else:
            messages.error(
                request,
                "Invalid refund action."
            )

    return redirect("refund_dashboard")
def register(request):
    if request.method == "POST":
        form = UserCreationForm(request.POST)

        if form.is_valid():
            user = form.save()
            login(request, user)
            return redirect("main_dashboard")
    else:
        form = UserCreationForm()

    return render(request, "register.html", {"form": form})