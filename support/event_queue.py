
import queue
import threading

# Store active subscribers for each conversation
subscribers = {}

# Protect subscriber operations across threads
subscribers_lock = threading.Lock()


def subscribe(conversation_id):
    q = queue.Queue()

    with subscribers_lock:
        if conversation_id not in subscribers:
            subscribers[conversation_id] = []

        subscribers[conversation_id].append(q)

    return q


def unsubscribe(conversation_id, q):
    with subscribers_lock:
        if conversation_id in subscribers:
            if q in subscribers[conversation_id]:
                subscribers[conversation_id].remove(q)

            if not subscribers[conversation_id]:
                del subscribers[conversation_id]


def publish(conversation_id, event):
    with subscribers_lock:
        active_subscribers = list(
            subscribers.get(conversation_id, [])
        )

    for q in active_subscribers:
        q.put(event)


# Sentinel value - tells SSE stream to stop
DONE = {"type": "done"}
