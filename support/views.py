from django.shortcuts import render, get_object_or_404
from django.http import JsonResponse
from django.contrib.auth.decorators import login_required
import json

from orders.models import Order
from .models import Conversation, Message
from .agents import run_support_agent


@login_required
def chat(request, order_id):

    if request.method == 'POST':

        data = json.loads(request.body)

        user_message = data.get("message")

        if not user_message:
            return JsonResponse(
                {"error": "Empty message"},
                status=400
            )

        order = get_object_or_404(
            Order,
            id=order_id,
            user=request.user
        )

        conversation, created = Conversation.objects.get_or_create(
            user=request.user,
            order=order
        )

        # Save user message
        Message.objects.create(
            conversation=conversation,
            role="user",
            content=user_message
        )

        # Run AI support agent
        reply = run_support_agent(
            user_message,
            conversation.id,
            order.id,
            request.user.id
        )

        # Save AI reply
        Message.objects.create(
            conversation=conversation,
            role="assistant",
            content=reply
        )

        return JsonResponse({
            "reply": reply
        })

    return JsonResponse(
        {"error": "POST request required"},
        status=405
    )