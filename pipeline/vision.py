"""Receipt image -> validated Receipt using a vision LLM (Gemini)."""
import base64
from typing import Optional

from pipeline import config
from pipeline.schemas import Receipt

PROMPT = f"""You read photos/screenshots of receipts, invoices and payment confirmations
(Pakistan: Rs./PKR, JazzCash/Easypaisa/bank-app screenshots, restaurant and grocery bills).
Extract: merchant, date (YYYY-MM-DD), line items (name, quantity, line total), grand total paid,
currency (default PKR) and the best category from: {', '.join(config.CATEGORIES)}.
Use the final amount paid as `total` (after tax/discount). If the date is missing leave it empty.
Never invent items that are not visible."""


class ReceiptExtractionError(RuntimeError):
    pass


def get_llm(model: Optional[str] = None, temperature: float = 0.0):
    from langchain_google_genai import ChatGoogleGenerativeAI

    if not config.GOOGLE_API_KEY:
        raise ReceiptExtractionError("GOOGLE_API_KEY is not configured")
    return ChatGoogleGenerativeAI(model=model or config.LLM_MODEL, google_api_key=config.GOOGLE_API_KEY,
                                  temperature=temperature)


def extract_receipt(image_bytes: bytes, mime_type: str = "image/jpeg", llm=None) -> Receipt:
    from langchain_core.messages import HumanMessage

    llm = llm or get_llm()
    b64 = base64.b64encode(image_bytes).decode()
    msg = HumanMessage(content=[
        {"type": "text", "text": PROMPT},
        {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{b64}"}},
    ])
    try:
        result = llm.with_structured_output(Receipt).invoke([msg])
        return result if isinstance(result, Receipt) else Receipt.model_validate(result)
    except Exception as exc:  # noqa: BLE001 - surface any model/validation failure uniformly
        raise ReceiptExtractionError(f"Could not read receipt: {exc}") from exc
