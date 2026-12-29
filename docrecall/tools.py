"""The agent's calculator and web lookup, and how all three tools are described to the model.

The third tool, searching the PDF, is in ingest.py.
"""

import ast
import operator
import os
from dataclasses import dataclass
from decimal import Decimal

from tavily import TavilyClient

MAX_EXPRESSION = 200
MAX_POWER = 100
MAX_RESULT = Decimal(10) ** 30
WEB_RESULTS = 3
WEB_TEXT_LENGTH = 1000


def power(base: Decimal, exponent: Decimal) -> Decimal:
    if abs(exponent) > MAX_POWER:
        raise ValueError("The power is too large.")
    return base**exponent


OPERATIONS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Mod: operator.mod,
    ast.Pow: power,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}


def work_out(node: ast.AST) -> Decimal:
    """Only numbers and the operations above get through, so the text can never run as code."""
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return Decimal(str(node.value))
    if isinstance(node, ast.BinOp) and type(node.op) in OPERATIONS:
        return OPERATIONS[type(node.op)](work_out(node.left), work_out(node.right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in OPERATIONS:
        return OPERATIONS[type(node.op)](work_out(node.operand))
    raise ValueError("Only numbers and + - * / % ** ( ) are allowed.")


def calculate(expression: str) -> str:
    if len(expression) > MAX_EXPRESSION:
        raise ValueError("The sum is too long.")
    try:
        # Decimal, because ordinary Python numbers make 0.1 + 0.2 come out as 0.30000000000000004
        result = work_out(ast.parse(expression.replace(",", "").strip(), mode="eval").body)
    except (SyntaxError, ArithmeticError) as error:
        raise ValueError("This sum cannot be worked out.") from error
    if abs(result) > MAX_RESULT or 0 < abs(result) < 1 / MAX_RESULT:  # written out, either would be very long
        raise ValueError("The result is too large or too small.")
    return format(result.normalize(), "f")


@dataclass
class WebResult:
    title: str
    url: str
    text: str


def web_lookup(query: str) -> list[WebResult]:
    client = TavilyClient(api_key=os.environ["TAVILY_API_KEY"])
    results = client.search(query, max_results=WEB_RESULTS)["results"]
    return [WebResult(r["title"], r["url"], r["content"][:WEB_TEXT_LENGTH]) for r in results]


def describe_tool(name: str, description: str, argument: str, argument_description: str) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": {argument: {"type": "string", "description": argument_description}},
                "required": [argument],
            },
        },
    }


TOOLS = [
    describe_tool("search_pdf", "Finds the passages of the PDF closest in meaning to the query.", "query", "What to look for"),
    describe_tool("web_lookup", "Searches the web.", "query", "What to look for"),
    describe_tool("calculator", "Works out a sum.", "expression", "Numbers with + - * / % ** ( ), such as 2480 * 15 / 100"),
]
ARGUMENT_OF = {t["function"]["name"]: t["function"]["parameters"]["required"][0] for t in TOOLS}
