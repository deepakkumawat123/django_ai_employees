from django.shortcuts import render, get_object_or_404
from django.http import JsonResponse
from django.contrib.auth.decorators import login_required
import json
from django.contrib.admin.views.decorators import staff_member_required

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
@staff_member_required
def dashboard(request):
    conversations = Conversation.objects.all().order_by("-created_at")
    print('conversations===>', conversations)
    context = {
        'conversations': conversations,
    }
    return render(request, "support/dashboard.html", context)


@staff_member_required
def conversation_detail(request, conversation_id):
    conversation = get_object_or_404(Conversation, id=conversation_id)
    messages = conversation.messages.order_by("created_at")
    agentlogs = conversation.agentlogs.order_by("created_at")

    context = {
        "conversation": conversation,
        "messages": messages,
        "agentlogs": agentlogs
    }
    return render(request, "support/conversation_detail.html", context)