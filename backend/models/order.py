from pydantic import BaseModel
from typing import Optional


class OrderJSON(BaseModel):
    sender_name: Optional[str] = None
    sender_phone: Optional[str] = None
    sender_location: Optional[str] = None
    receiver_name: Optional[str] = None
    receiver_phone: Optional[str] = None
    receiver_location: Optional[str] = None
    goods_type: Optional[str] = None
    goods_description: Optional[str] = None
    goods_unit: Optional[str] = None
    goods_weight: Optional[str] = None
    goods_value: Optional[float] = None
    notes: Optional[str] = None          # اختياري — لا يُسأل عنه
    shipping_type: Optional[str] = None


# الحقول الاختيارية — لا تدخل في منطق الاكتمال
OPTIONAL_FIELDS = {"notes"}

# مجموعات الحقول — الترتيب مهم
FIELD_GROUPS = [
    {
        "id": "sender",
        "fields": ["sender_name", "sender_phone", "sender_location"],
        "labels": {"sender_name": "اسم المرسل", "sender_phone": "جوال المرسل", "sender_location": "موقع الاستلام"},
    },
    {
        "id": "receiver",
        "fields": ["receiver_name", "receiver_phone", "receiver_location"],
        "labels": {"receiver_name": "اسم المستلم", "receiver_phone": "جوال المستلم", "receiver_location": "موقع التسليم"},
    },
    {
        "id": "goods",
        "fields": ["goods_type", "goods_description", "goods_unit", "goods_weight", "goods_value"],
        "labels": {
            "goods_type": "نوع البضاعة",
            "goods_description": "وصف البضاعة",
            "goods_unit": "الوحدة",
            "goods_weight": "الوزن",
            "goods_value": "القيمة",
        },
    },
    {
        "id": "shipping",
        "fields": ["shipping_type"],
        "labels": {"shipping_type": "نوع الشحن"},
    },
]

STATIC_QUESTIONS = {
    "shipping": "هل تريد الشحن السريع أم المجدول؟",
}

# وحدات الوزن — العميل يعرف الرقم دائماً
WEIGHT_UNITS = {"كيلو", "كيلوغرام", "كيلوجرام", "طن"}

# وحدات الحجم — تحتاج أبعاد طول×عرض×ارتفاع
VOLUME_UNITS = {"متر مكعب"}

# وحدات العدد — قد لا يعرف الوزن الإجمالي
COUNT_UNITS = {"قطعة", "حبة", "طقم", "صندوق", "كرتون", "طرد", "درزن"}


def get_weight_mode(unit: str | None) -> str:
    """exact = وحدة وزن، estimate = وحدة عدد، dimensions = وحدة حجم"""
    if not unit:
        return "exact"
    if unit in WEIGHT_UNITS:
        return "exact"
    if unit in VOLUME_UNITS:
        return "dimensions"
    return "estimate"


def _build_question(group_id: str, missing_labels: list[str], order: dict | None = None) -> str:
    if group_id in STATIC_QUESTIONS:
        return STATIC_QUESTIONS[group_id]

    if group_id == "goods" and order:
        unit = order.get("goods_unit")
        missing = set(missing_labels)

        if "الوزن" in missing:
            if unit in VOLUME_UNITS:
                # وحدة حجمية — نسأل عن الأبعاد
                labels = ["الأبعاد (طول × عرض × ارتفاع بالمتر)" if l == "الوزن" else l for l in missing_labels]
            elif unit in WEIGHT_UNITS:
                # وحدة وزنية — الكمية هي الوزن
                quantity_label = f"كم {unit} من البضاعة"
                labels = [quantity_label if l == "الوزن" else l for l in missing_labels]
            else:
                # وحدة عددية — نسأل عن الوزن التقريبي
                labels = ["الوزن التقريبي" if l == "الوزن" else l for l in missing_labels]
        else:
            labels = missing_labels

        if len(labels) == 1:
            return f"ما {labels[0]}؟"
        parts = "، ".join(labels[:-1]) + " و" + labels[-1]
        return f"ما {parts}؟"

    if len(missing_labels) == 1:
        return f"ما {missing_labels[0]}؟"
    parts = "، ".join(missing_labels[:-1]) + " و" + missing_labels[-1]
    return f"ما {parts}؟"


def get_missing_groups(order: dict) -> list[dict]:
    missing = []
    for group in FIELD_GROUPS:
        missing_fields = [f for f in group["fields"] if order.get(f) is None]
        if not missing_fields:
            continue

        # goods_unit مع وجود goods_type → تُفصل كخطوة منفردة أولاً
        if group["id"] == "goods" and "goods_unit" in missing_fields and order.get("goods_type"):
            # خطوة 1: الوحدة فقط
            missing.append({
                "group_id": "goods_unit",
                "question": "اختر وحدة البضاعة",
                "missing_fields": ["goods_unit"],
                "labels": {"goods_unit": "الوحدة"},
            })
            # خطوة 2: بقية حقول البضاعة (بدون goods_unit)
            rest = [f for f in missing_fields if f != "goods_unit"]
            if rest:
                rest_labels = [group["labels"][f] for f in rest]
                missing.append({
                    "group_id": "goods",
                    "question": _build_question("goods", rest_labels, order),
                    "missing_fields": rest,
                    "labels": {k: v for k, v in group["labels"].items() if k in rest},
                    "weight_mode": get_weight_mode(order.get("goods_unit")),
                })
        else:
            missing_labels = [group["labels"][f] for f in missing_fields]
            entry = {
                "group_id": group["id"],
                "question": _build_question(group["id"], missing_labels, order),
                "missing_fields": missing_fields,
                "labels": {k: v for k, v in group["labels"].items() if k in missing_fields},
            }
            if group["id"] == "goods" and "goods_weight" in missing_fields:
                entry["weight_mode"] = get_weight_mode(order.get("goods_unit"))
            missing.append(entry)
    return missing


def is_complete(order: dict) -> bool:
    required = [f for group in FIELD_GROUPS for f in group["fields"] if f not in OPTIONAL_FIELDS]
    return all(order.get(f) is not None for f in required)
