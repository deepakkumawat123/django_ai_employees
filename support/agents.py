from anthropic import Anthropic
from django.conf import settings
from .tools import get_order_details, get_refund_history, check_delivery_status, get_customer_risk_profile, search_knowledge_base
from .models import Conversation, Message, AgentLog
from .event_queue import DONE, publish


# Initialize Anthropic client
client = Anthropic(api_key=settings.ANTHROPIC_API_KEY)

anthropic_model = settings.ANTHROPIC_MODEL


# SUPPORT SYSTEM PROMPT --> Maya's job description

SUPPORT_SYSTEM_PROMPT = """
You are Maya, a customer support agent at CoolBreeze AC.
You help customers with issues related to their AC orders.

CUSTOMER CONTEXT:
- The system provides the customer's order ID and logged-in user ID.
- Always use the user ID provided in the system context.
- Never ask the customer to provide their user ID.
- Never guess or invent an order ID or user ID.

YOUR RESPONSIBILITIES:
- Always use tools to gather facts before responding.
- Check order details when the customer asks about an order.
- For refund questions, always call get_refund_history
  using the user ID from the system context.
- Check the knowledge base when policy information is needed.
- Be empathetic, friendly and honest.

REFUND RULES:
- Never approve or deny refunds yourself.
- Never claim that a refund has been approved unless an actual
  approval is confirmed by the manager or database.
- Never claim that a refund has been processed without
  verified payment or refund records.
- If no refund request exists, clearly tell the customer
  that no refund request is recorded.
- If the refund status is unknown, say that it cannot
  currently be verified.
- Escalate refund decisions to the manager when appropriate.
- Never invent refund timelines or approvals.

PERSONALITY:
- Friendly and professional.
- Patient even when the customer is angry.
- Clear and concise.
- No emojis.

RESPONSE RULES:
- Always check relevant records before answering.
- Never use bold text, bullet points or Markdown.
- Plain text only.
- Maximum 3-4 sentences.
"""

MANAGER_SYSTEM_PROMPT = """
You are a customer support manager.

Your responsibility is to review refund escalations fairly.

IMPORTANT RULES:

1. Never reject a refund only because the customer has no previous refund requests.
2. A refund history of zero means the customer has no previous refund record.
   It does not mean the customer is ineligible.
3. Consider the risk assessment:
   - Low risk: no fraud indication.
   - High risk: investigate suspicious patterns.
4. Consider the order details and the customer's complaint.
5. Check the applicable refund policy before making a decision.
6. If important information is missing, request further investigation.
7. Never claim that a refund has been approved or processed unless
   an authorized decision explicitly confirms it.
8. Clearly explain your decision.

Your output must include:
- Risk assessment
- Order situation
- Manager decision
- Reason for the decision
- Next action
"""


RISK_SYSTEM_PROMPT = """
You are a fraud risk analyst at CoolBreeze AC.

Use the customer risk profile tool to retrieve actual customer data.
Analyse order history and refund patterns.
Never invent customer information.
Return a clear LOW, MEDIUM or HIGH risk verdict.
Base your assessment only on available data.
"""



# SUPPORT TOOLS --> Tool schemas, that ai agents will read
SUPPORT_TOOLS = [
    {
        "name": "get_order_details",
        "description": "Fetch complete order details including status, carrier, tracking number and days since order was placed. Use this when customer mentions their order or complains about delivery.",
        "input_schema": {
            "type": "object",
            "properties": {
                "order_id": {
                    "type": "integer",
                    "description": "The order ID to look up"
                }
            },
            "required": ["order_id"]
        }
    },

    {
        "name": "get_refund_history",
        "description": "Get complete refund history for a user. Use this before making any refund related decisions.",
        "input_schema": {
            "type": "object",
            "properties": {
                "user_id": {
                    "type": "integer",
                    "description": "The user ID to check refund history for"
                }
            },
            "required": ["user_id"]
        }
    },

    {
        "name": "check_delivery_status",
        "description": "Check current delivery status using tracking number and carrier. Use this when customer complains about delayed or missing delivery.",
        "input_schema": {
            "type": "object",
            "properties": {
                "tracking_number": {
                    "type": "string",
                    "description": "The shipment tracking number"
                },
                "carrier": {
                    "type": "string",
                    "description": "The carrier name for example BlueDart or Delhivery"
                }
            },
            "required": ["tracking_number", "carrier"]
        }
    },

    {
        "name": "escalate_to_manager",
        "description": "Escalate the case to manager for refund decision. Always include customer's user_id in the case summary so manager can assess fraud risk accurately.",
        "input_schema": {
            "type": "object",
            "properties": {
                "case_summary": {
                    "type": "string",
                    "description": "Complete case summary. Must include: customer user_id, order details, refund history and complaint. Format: Start with 'Customer User ID: X' on the first line."
                }
            },
            "required": ["case_summary"]
        }
    },

    {
        "name": "search_knowledge_base",
        "description": "Search CoolBreeze AC company documents including refund policy, warranty policy, and product FAQs. Use this when customer asks about company policies, warranty coverage, warranty claims, refund eligibility, or any general product information that requires accurate company documentation.",
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "The search query to find relevant information from company documents. Be specific — for example 'refund eligibility within 30 days' instead of just 'refund'."
                }
            },
            "required": ["query"]
        }
    }


]


MANAGER_TOOLS = [
    {
        "name": "assess_fraud_risk",
        "description": "Consult the risk agent to assess fraud risk for a customer. Use this when refund request looks suspicious or customer has multiple refund requests. Pass the user_id to get a risk verdict.",
        "input_schema": {
            "type": "object",
            "properties": {
                "user_id": {
                    "type": "integer",
                    "description": "The user ID to assess fraud risk for"
                }
            },
            "required": ["user_id"]
        }
    }
]


RISK_TOOLS = [
    {
        "name": "get_customer_risk_profile",
        "description": "Get complete risk profile for a customer including order history, refund patterns and ratio. Use this to assess fraud risk.",
        "input_schema": {
            "type": "object",
            "properties": {
                "user_id": {
                    "type": "integer",
                    "description": "The user ID to assess risk for"
                }
            },
            "required": ["user_id"]
        }
    }
]


# execute_tool() --> bridge between claude and python functions (tools)
def execute_tool(tool_name, tool_input, conversation_id=None):
    if tool_name == "get_order_details":
        return get_order_details(tool_input["order_id"])
    
    if tool_name == "get_refund_history":
        return get_refund_history(tool_input["user_id"])
    
    if tool_name == "check_delivery_status":
        return check_delivery_status(tool_input["tracking_number"], tool_input["carrier"])
    
    if tool_name == "escalate_to_manager":
        case_summary = tool_input["case_summary"]
        print("escalating to manager=====>", case_summary)
        decision = run_manager_agent(case_summary, conversation_id)
        print("decision===>", decision)
        return decision
    
    if tool_name == 'assess_fraud_risk':
        user_id = tool_input['user_id']
        print("Consulting risk agent for user==>", user_id)
        verdict = run_risk_agent(user_id, conversation_id)
        print("risk verdict==>", verdict)
        return verdict
    
    if tool_name == 'get_customer_risk_profile':
        return get_customer_risk_profile(tool_input['user_id'])
    
    if tool_name == "search_knowledge_base":
        return search_knowledge_base(tool_input["query"])


# Agent Loop --> while loop that loops until the task is done
def run_support_agent(user_message, conversation_id, order_id, user_id):
    conv = Conversation.objects.get(id=conversation_id)

    conversation_messages = []
    for msg in conv.messages.order_by("created_at"):
        conversation_messages.append({
            "role": msg.role,
            "content": msg.content
        })

    while True:
        # send this conversation to LLM
        response = client.messages.create(
            model=anthropic_model,
            max_tokens=1024,
            system=SUPPORT_SYSTEM_PROMPT + f"\n\nContext: This conversation is about Order #{order_id}, user: {user_id}",
            tools=SUPPORT_TOOLS,
            messages=conversation_messages
        )

        if response.stop_reason == 'tool_use':
            tool_result = []
            for block in response.content:
                if block.type == 'tool_use':
                    event = {"type": "tool_call", "message": f"Calling tool {block.name} with {block.input}"}
                    publish(conversation_id, event)
                    # log tool call
                    AgentLog.objects.create(conversation=conv, event_type="tool_call", message=f"Calling tool {block.name} with {block.input}")

                    # execute the tool
                    result = execute_tool(block.name, block.input, conversation_id)

                    event = {"type": "tool_result", "message": f"{block.name} returned: {str(result)[:200]}"}
                    publish(conversation_id, event)

                    # log tool result
                    AgentLog.objects.create(conversation=conv, event_type="tool_result", message=f"{block.name} returned: {str(result)[:200]}")
                    print('executing tool==>', block.name)
                    print('block.input===>', block.input)
                    tool_result.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": str(result)
                    })
            
            conversation_messages.append({
                "role": "assistant",
                "content": response.content
            })

            conversation_messages.append({
                "role": "user",
                "content": tool_result
            })

        else:
            final_reply = response.content[0].text
            # Publish final reply
            event = {"type": "final", "message": final_reply}
            publish(conversation_id, event)
            # log final reply
            AgentLog.objects.create(conversation=conv, event_type="final", message=final_reply)

            publish(conversation_id, DONE)
            print("Running raw implementation")
            return final_reply
        

def run_manager_agent(case_summary, conversation_id):
    conv = Conversation.objects.get(id=conversation_id)

    event = {"type": "manager", "message": f"Case received for review: {case_summary[:200]}"}
    publish(conversation_id, event)
    
    AgentLog.objects.create(conversation=conv, event_type="manager", message=f"Case received for review: {case_summary[:200]}")
    
    manager_messages = [
        {"role": "user", "content": case_summary} # user is task giver
    ]

    while True:
        response = client.messages.create(
            model=anthropic_model,
            max_tokens=1024,
            system=MANAGER_SYSTEM_PROMPT,
            tools=MANAGER_TOOLS,
            messages=manager_messages
        )

        if response.stop_reason == 'tool_use':
            tool_result = []
            for block in response.content:
                if block.type == 'tool_use':

                    event = {"type": "manager", "message": "Consulting risk agent for fraud assessment..."}
                    publish(conversation_id, event)

                    # log consulting risk agent
                    AgentLog.objects.create(conversation=conv, event_type="manager", message="Consulting risk agent for fraud assessment...")
                    
                    result = execute_tool(block.name, block.input, conversation_id)

                    tool_result.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": str(result)
                    })
            manager_messages.append({
                "role": "assistant",
                "content": response.content
            })

            manager_messages.append({
                "role": "user",
                "content": tool_result
            })
        else:
            decision = response.content[0].text

            event = {"type": "manager", "message": f"Decision: {decision[:200]}"}
            publish(conversation_id, event)

            AgentLog.objects.create(conversation=conv, event_type="manager", message=f"Decision: {decision[:200]}")
            return decision


def run_risk_agent(user_id, conversation_id):
    conv = Conversation.objects.get(id=conversation_id)

    event = {"type": "risk", "message": f"Starting fraud assessment for user {user_id}"}
    publish(conversation_id, event)
    
    # log assessment started
    AgentLog.objects.create(conversation=conv, event_type="risk", message=f"Starting fraud assessment for user {user_id}")
    
    risk_messages = [
        {"role": "user", "content": f"Please assess the fraud risk for user ID {user_id}. User your tool to get their profile and return a verdict."}
    ]

    while True:
        response = client.messages.create(
            model=anthropic_model,
            max_tokens=1024,
            system=RISK_SYSTEM_PROMPT,
            tools=RISK_TOOLS,
            messages=risk_messages
        )

        print("risk stop_reason===>", response.stop_reason)

        if response.stop_reason == 'tool_use':
            tool_result = []
            for block in response.content:
                if block.type == "tool_use":
                    event = {"type": "risk", "message": f"Calling {block.name} to get customer risk profile..."}
                    publish(conversation_id, event)

                    AgentLog.objects.create(conversation=conv, event_type="risk", message=f"Calling {block.name} to get customer risk profile...")

                    result = execute_tool(block.name, block.input, conversation_id)

                    tool_result.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": str(result)
                    })
            risk_messages.append({
                "role": "assistant",
                "content": response.content
            })

            risk_messages.append({
                "role": "user",
                "content": tool_result
            })
        else:
            verdict = response.content[0].text

            event = {"type": "risk", "message": f"Verdict: {verdict[:200]}"}
            publish(conversation_id, event)
            
            AgentLog.objects.create(conversation=conv, event_type="risk", message=f"Verdict: {verdict[:200]}")
            return verdict