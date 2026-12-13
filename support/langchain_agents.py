
from django.conf import settings
from langchain.tools import tool
from langchain_ollama import ChatOllama
from langchain.agents import create_agent
from .langchain_tools import (
    get_order_details,
    get_refund_history as get_refund_history_tool,
    check_delivery_status,
    search_knowledge_base,
    get_customer_risk_profile,
)
from .agents import SUPPORT_SYSTEM_PROMPT, MANAGER_SYSTEM_PROMPT, RISK_SYSTEM_PROMPT
from langgraph.checkpoint.memory import InMemorySaver
from .models import Conversation, AgentLog
from langchain.agents.middleware import wrap_tool_call
from .event_queue import publish, DONE
import re

llm = ChatOllama(
    model="qwen2.5:3b",
    temperature=0.3,
)

SUPPORT_TOOLS = [
    get_order_details,
    check_delivery_status,
    search_knowledge_base,
]

checkpointer = InMemorySaver()


def run_support_agent_langchain(user_message, conversation_id, order_id, user_id):
    conv = Conversation.objects.get(id=conversation_id)

    order_details = get_order_details.invoke({
        "order_id": order_id
    })

    @tool
    def get_current_order_details() -> dict:
        """Get details of the current customer's order. Never ask for order ID."""
        return order_details

    @tool
    def get_refund_history() -> dict:
        """Check refund history using the logged-in customer's ID."""
        return get_refund_history_tool.invoke({
            "user_id": user_id
        })

    @tool
    def escalate_to_manager(case_summary: str) -> dict:
        """Escalate the customer's complaint to the manager."""
        manager_summary = (
            f"Customer User ID: {user_id}\n"
            f"Order ID: {order_id}\n"
            f"Customer Complaint: {case_summary}"
        )

        return run_manager_agent_langchain(
            manager_summary,
            conversation_id,
            user_id
        )

    config = {
        "configurable": {
            "thread_id": str(conversation_id)
        }
    }

    contextual_message = f"""
CURRENT CUSTOMER CONTEXT:
User ID: {user_id}
Current Order ID: {order_id}

For refund requests, use the current Order ID {order_id}.
Never ask the customer for it.

CURRENT ORDER DETAILS FROM DATABASE:
{order_details}

CUSTOMER MESSAGE:
{user_message}

IMPORTANT:
- You already have the customer's Order ID.
- Never ask the customer to provide their Order ID.
- Answer tracking questions using supplied order details.
- Use get_current_order_details when needed.
- If the customer needs manager escalation, ACTUALLY CALL
  the escalate_to_manager tool. Never write the tool call
  as plain text in your response.
"""

    @wrap_tool_call
    def log_tool_calls_middleware(request, handler):
        tool_name = request.tool_call["name"]
        tool_args = request.tool_call["args"]

        event = {
            "type": "tool_call",
            "message": f"Calling tool {tool_name} with {tool_args}"
        }
        publish(conversation_id, event)

        AgentLog.objects.create(
            conversation=conv,
            event_type="tool_call",
            message=f"Calling tool {tool_name} with {tool_args}"
        )

        result = handler(request)

        event = {
            "type": "tool_result",
            "message": f"{tool_name} returned: {str(result.content)[:200]}"
        }
        publish(conversation_id, event)

        AgentLog.objects.create(
            conversation=conv,
            event_type="tool_result",
            message=f"{tool_name} returned: {str(result.content)[:200]}"
        )

        return result

    support_agent = create_agent(
        model=llm,
        tools=[
            get_current_order_details,
            check_delivery_status,
            search_knowledge_base,
            get_refund_history,
            escalate_to_manager
        ],
        system_prompt=SUPPORT_SYSTEM_PROMPT,
        checkpointer=checkpointer,
        middleware=[log_tool_calls_middleware]
    )

    result = support_agent.invoke(
        {
            "messages": [
                {
                    "role": "user",
                    "content": contextual_message
                }
            ]
        },
        config=config
    )

    content = result["messages"][-1].content

    if isinstance(content, str):
        final_reply = content
    else:
        final_reply = "\n".join(
            block["text"]
            for block in content
            if isinstance(block, dict) and block.get("type") == "text"
        )

    event = {
        "type": "final",
        "message": final_reply
    }
    publish(conversation_id, event)

    AgentLog.objects.create(
        conversation=conv,
        event_type="final",
        message=final_reply
    )

    publish(conversation_id, DONE)

    print("Running LangChain implementation")

    return final_reply


def run_risk_agent_langchain(user_id, conversation_id):
    conv = Conversation.objects.get(id=conversation_id)

    risk_profile = get_customer_risk_profile.invoke({
        "user_id": user_id
    })

    risk_agent = create_agent(
        model=llm,
        tools=[get_customer_risk_profile],
        system_prompt=RISK_SYSTEM_PROMPT
    )

    result = risk_agent.invoke({
        "messages": [
            {
                "role": "user",
                "content": (
                    f"Assess the customer risk using this database profile:\n"
                    f"{risk_profile}\n\n"
                    "First write exactly one classification in this format:\n"
                    "RISK LEVEL: LOW\n"
                    "or RISK LEVEL: MEDIUM\n"
                    "or RISK LEVEL: HIGH\n"
                    "Then briefly explain the reason. The classification "
                    "must be consistent with your explanation."
                )
            }
        ]
    })

    risk_reply = result["messages"][-1].content

    if not isinstance(risk_reply, str):
        risk_reply = str(risk_reply)

    # Extract only the explicit risk classification
    match = re.search(
        r"RISK LEVEL\s*:\s*(LOW|MEDIUM|HIGH)\b",
        risk_reply,
        re.IGNORECASE
    )

    if match:
        risk_level = match.group(1).lower()
    else:
        risk_level = None

    AgentLog.objects.create(
        conversation=conv,
        event_type="risk",
        message=risk_reply,
        risk_level=risk_level
    )

    return {
        "risk_level": risk_level,
        "assessment": risk_reply,
        "profile": risk_profile
    }


def run_manager_agent_langchain(case_summary, conversation_id, user_id):
    conv = Conversation.objects.get(id=conversation_id)

    risk_result = run_risk_agent_langchain(
        user_id,
        conversation_id
    )

    manager_prompt = f"""
You are the CoolBreeze AC Manager Agent.

Customer complaint:
{case_summary}

Customer risk assessment:
{risk_result}

Review the complaint and risk assessment.
Provide a short manager decision.
Do not invent any customer or order information.
"""

    result = llm.invoke(
        [
            ("system", MANAGER_SYSTEM_PROMPT),
            ("human", manager_prompt)
        ]
    )

    manager_reply = result.content

    AgentLog.objects.create(
        conversation=conv,
        event_type="manager",
        message=manager_reply
    )

    return {
        "manager_decision": manager_reply,
        "risk_assessment": risk_result
    }
