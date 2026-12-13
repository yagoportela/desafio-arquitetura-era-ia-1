import json
import re

from .ports import Gateway
from .schemas import OrderData, TicketInput

ORDER_FORMAT = re.compile(r"^#\d{6}$")


def extract(ticket: TicketInput, gateway: Gateway) -> OrderData:
    text = gateway.complete("helpdesk-extract", "extract", ticket.text)
    data = json.loads(text)
    order_number = data.get("order_number")
    if order_number is not None and not ORDER_FORMAT.match(order_number):
        raise ValueError("Número de pedido em formato inválido")
    return OrderData(
        ticket_id=ticket.ticket_id,
        order_number=order_number,
        product=data.get("product"),
    )
