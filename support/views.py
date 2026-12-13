from django.shortcuts import render, get_object_or_404
import json
from django.http import JsonResponse, StreamingHttpResponse
import time
from .tools import get_refund_history as get_user_refund_history
from .agents import run_support_agent
from .event_queue import publish, subscribe, unsubscribe
from .models import Conversation, Message, AgentLog

from orders.models import Order
from django.contrib.admin.views.decorators import staff_member_required
from .langchain_agents import run_support_agent_langchain



def chat(request, order_id):
    if request.method == 'POST':
        data = json.loads(request.body)
        user_message = data.get("message")

        if not user_message:
            return JsonResponse({"error": "Empty message"}, status=400)
        
        order = get_object_or_404(Order, id=order_id, user=request.user)

        conversation, created = Conversation.objects.get_or_create(user=request.user, order=order)

        Message.objects.create(conversation=conversation, role="user", content=user_message)

        event = {"type": "user_message", "message": user_message, "name": request.user.first_name}
        publish(conversation.id, event)

        # send user message and conversation to LLM
        # reply = run_support_agent(user_message, conversation.id, order.id, request.user.id)

        
        # Check refund status directly using Django
        message_lower = user_message.lower()

        is_refund_status_question = (
            "refund" in message_lower
            and any(word in message_lower for word in [
                "status", "processed", "process", "received",
                "check", "where"
            ])
        )

        if is_refund_status_question:
            refund_data = get_user_refund_history(request.user.id)

            order_refunds = [
                refund for refund in refund_data["history"]
                if refund["order_id"] == order.id
            ]

            if not order_refunds:
                reply = (
                    f"There is no refund request recorded for Order #{order.id}. "
                    "Therefore, no refund is currently shown as processed."
                )
            else:
                latest_refund = order_refunds[0]
                refund_status = latest_refund["status"]

                reply = (
                    f"Your refund request for Order #{order.id} "
                    f"is recorded with status: {refund_status}."
                )

            Message.objects.create(
                conversation=conversation,
                role="assistant",
                content=reply
            )

            publish(conversation.id, {
                "type": "final",
                "message": reply
            })
            publish(conversation.id, {"type": "done"})

            return JsonResponse({"reply": reply})

        # Normal questions continue to the AI agent
        reply = run_support_agent_langchain(
            user_message,
            conversation.id,
            order.id,
            request.user.id
        )
  # store the LLM reply
        Message.objects.create(conversation=conversation, role="assistant", content=reply)
        
        # time.sleep(5)
        return JsonResponse({"reply": reply})
    

@staff_member_required
def dashboard(request):
    conversations = Conversation.objects.all().order_by("-created_at")
    print('conversations===>', conversations)
    context = {
        'conversations': conversations,
    }
    return render(request, "support/dashboard.html", context)

@staff_member_required
def manager_dashboard(request):

    manager_logs = AgentLog.objects.filter(
        event_type="manager"
    ).select_related(
        "conversation",
        "conversation__user",
        "conversation__order"
    ).order_by("-created_at")

    context = {
        "manager_logs": manager_logs,
        "total_decisions": manager_logs.count(),
    }

    return render(request, "support/manager_dashboard.html", context)


@staff_member_required
def risk_dashboard(request):
    risk_logs = AgentLog.objects.filter(
        event_type="risk",
        risk_level__isnull=False
    ).select_related(
        "conversation",
        "conversation__user",
        "conversation__order"
    ).order_by("-created_at")

    context = {
        "risk_logs": risk_logs,
        "total_assessments": risk_logs.count(),
        "low_risk": risk_logs.filter(risk_level="low").count(),
        "medium_risk": risk_logs.filter(risk_level="medium").count(),
        "high_risk": risk_logs.filter(risk_level="high").count(),
        "high_risk_alerts": risk_logs.filter(risk_level="high").count(),
    }

    return render(request, "support/risk_dashboard.html", context)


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


# @staff_member_required
def conversation_stream(request, conversation_id):
    def event_stream(conversation_id):
        q = subscribe(conversation_id)

        try:
            while True:
                event = q.get() # wait for the next event

                yield f"data: {json.dumps(event)}\n\n"
        finally:
            unsubscribe(conversation_id, q)
    response = StreamingHttpResponse(event_stream(conversation_id), content_type="text/event-stream")
    response["Cache-Control"] = "no-cache"
    response["X-Accel-Buffering"] = "no"
    return response