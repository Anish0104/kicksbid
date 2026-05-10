from flask import Blueprint, jsonify, request
from sqlalchemy import or_
from sqlalchemy.orm import selectinload

from ai_services import (
    analyze_sneaker_image,
    check_authenticity,
    chat_with_listing,
    parse_semantic_search,
    recommend_price,
)
from extensions import db
from models import Answer, Item, Question
from routes.search import get_current_bid
from time_utils import current_time

ai_bp = Blueprint("ai", __name__, url_prefix="/api")


@ai_bp.route("/price-recommend", methods=["POST"])
def price_recommend():
    """Return a Claude-generated reserve price range for a sneaker."""
    data = request.get_json(silent=True) or {}
    brand = data.get("brand", "").strip()
    model = data.get("model", "").strip()
    size = data.get("size")
    condition = data.get("condition", "new")

    if not brand or not model:
        return jsonify({"error": "brand and model are required"}), 400

    try:
        return jsonify(recommend_price(brand, model, size, condition))
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@ai_bp.route("/analyze-sneaker", methods=["POST"])
def analyze_sneaker():
    """Identify a sneaker from an uploaded image and assess its authenticity risk."""
    image_file = request.files.get("image")
    if not image_file:
        return jsonify({"error": "image file required"}), 400

    image_bytes = image_file.read()
    mime_type = image_file.content_type or "image/jpeg"

    try:
        details = analyze_sneaker_image(image_bytes, mime_type)
        auth = check_authenticity(image_bytes, mime_type)
        return jsonify({
            **details,
            "risk_level": auth.get("risk_level", "low"),
            "auth_notes": auth.get("notes", ""),
        })
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@ai_bp.route("/listing-chat", methods=["POST"])
def listing_chat():
    """Answer a buyer question using listing details and Q&A history as context."""
    data = request.get_json(silent=True) or {}
    question = data.get("question", "").strip()
    listing_id = data.get("listing_id")

    if not question or not listing_id:
        return jsonify({"error": "question and listing_id required"}), 400

    item = db.session.get(Item, listing_id)
    if item is None:
        return jsonify({"error": "listing not found"}), 404

    questions = (
        Question.query
        .options(selectinload(Question.answers).selectinload(Answer.rep))
        .filter_by(item_id=listing_id)
        .all()
    )
    qa_lines = []
    for q in questions:
        qa_lines.append(f"Q: {q.body}")
        for a in q.answers:
            qa_lines.append(f"A: {a.body}")

    context = (
        f"Title: {item.title}\nBrand: {item.brand}\nModel: {item.model_name}\n"
        f"Colorway: {item.colorway}\nSize: US {item.us_size}\nCondition: {item.condition}\n"
        f"Box included: {'Yes' if item.box_included else 'No'}\n"
        f"Description: {item.description}\n\nPrevious Q&A:\n"
        + ("\n".join(qa_lines) if qa_lines else "None")
    )

    try:
        return jsonify({"answer": chat_with_listing(question, context)})
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@ai_bp.route("/semantic-search", methods=["POST"])
def semantic_search():
    """Parse a natural language query and return matching open auction results."""
    data = request.get_json(silent=True) or {}
    query = data.get("query", "").strip()
    if not query:
        return jsonify({"error": "query is required"}), 400

    try:
        filters = parse_semantic_search(query)
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500

    now = current_time()
    item_query = Item.query.options(
        selectinload(Item.seller),
        selectinload(Item.category),
    ).filter(Item.status == "open", Item.close_time > now)

    if filters.get("brand"):
        item_query = item_query.filter(Item.brand.ilike(f"%{filters['brand']}%"))
    if filters.get("model"):
        item_query = item_query.filter(Item.model_name.ilike(f"%{filters['model']}%"))
    if filters.get("condition"):
        item_query = item_query.filter(Item.condition == filters["condition"])
    if filters.get("us_size"):
        item_query = item_query.filter(Item.us_size == filters["us_size"])
    if filters.get("q"):
        kw = filters["q"]
        item_query = item_query.filter(
            or_(
                Item.title.ilike(f"%{kw}%"),
                Item.brand.ilike(f"%{kw}%"),
                Item.model_name.ilike(f"%{kw}%"),
                Item.colorway.ilike(f"%{kw}%"),
            )
        )

    raw_items = item_query.order_by(Item.close_time.asc()).all()

    if filters.get("max_price") is not None:
        raw_items = [i for i in raw_items if get_current_bid(i) <= filters["max_price"]]

    results = [
        {
            "id": item.id,
            "title": item.title,
            "brand": item.brand,
            "model_name": item.model_name,
            "colorway": item.colorway,
            "us_size": item.us_size,
            "condition": item.condition,
            "current_bid": get_current_bid(item),
            "image_url": item.image_url,
            "url": f"/auctions/{item.id}",
            "close_time": item.close_time.isoformat(),
        }
        for item in raw_items
    ]

    return jsonify({"results": results, "filters": filters, "count": len(results)})
