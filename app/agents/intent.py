"""Dynamic scored intent router — natural language, not static scripts."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass
class IntentResult:
    intents: list[str]
    scores: dict[str, float]
    is_followup: bool = False
    is_affirmation: bool = False
    is_greeting: bool = False


AFFIRM = {
    "yes",
    "yes please",
    "yeah",
    "yep",
    "sure",
    "ok",
    "okay",
    "please do",
    "go ahead",
    "yup",
    "affirmative",
    "eh",
    "ehh",
    "ehh please",
    "aywa",
    "aiwa",
    "na3am",
    "naam",
    "yalla",
    "tmam",
    "tamam",
    "please",
    "yes pls",
    "نعم",
    "ايوا",
    "أيوا",
    "تمام",
    "يلا",
}
# Polite closings / gratitude — never catalog "we don't carry thanks"
THANKS_CLOSE = re.compile(
    r"^(?:"
    r"(?:ok(?:ay)?[,.\s]+)?(?:thanks|thank you|thx|ty|thankyou|merci|shukran|choukran|شكرا|شكراً|يسلمو|يسلموا)"
    r"(?:[,.\s]+(?:ok|okay|bye|goodbye|so much|a lot))?"
    r"|"
    r"(?:bye|goodbye|see you|cya|that'?s (?:all|it)|all good|nothing else|"
    r"no(?:thing)? (?:else|more)|i'?m good|im good)"
    r")[!?.\s]*$",
    re.I,
)
GREET_ONLY = re.compile(
    r"^(hi|hello|hey|hi there|good morning|good evening|hola|salam|"
    r"marhaba|ahla|ahlan|kifak|keefak|kifik|keefik|shlonak|shlonik|"
    r"مرحبا|أهلا|السلام عليكم|كيفك|شلونك)"
    r"([!?.،\s]|hello|how are you)*$",
    re.I,
)

PATTERNS: list[tuple[str, list[str], float]] = [
    (
        "human",
        [
            r"\bhuman\b",
            r"\bagent\b",
            r"\breal person\b",
            r"\brepresentative\b",
            r"speak to someone",
            r"speak to (a )?person",
            r"talk to someone",
            r"can i talk to someone",
            r"colleague",
            r"someone from (your )?team",
            r"take over",
            r"talk to (a )?person",
            r"customer service",
            r"want (a |to (speak to |talk to )?)?(human|person|agent)",
            r"connect me",
            r"موظف",
            r"شخص حقيقي",
            r"انسان",
            r"إنسان",
            r"حدا",
            r"أحد",
            r"احكي مع",
            r"أحكي مع",
            r"بدي (احكي|أحكي|موظف|حدا)",
            r"أريد التحدث",
            r"\bwa7ed\b",
            r"\binsan\b",
            r"\bhada\b",
            r"kelemi",
        ],
        5.5,
    ),
    (
        "refund_status",
        [
            r"where.*(is|did).*refund",
            r"refund.*(status|go through|went through|processed|arrive|amount|how much)",
            r"how much.*(refund|money back|استرجاع)",
            # Bare "how much?" only when refund is already in context — see sticky boost below
            r"did (the |my )?refund",
            r"did (the |my )?\d+.*refund",
            r"(bucks|dollars).*(go through|come back)",
            r"go through\?",
        ],
        5.5,
    ),
    (
        "cancel",
        [
            r"\bcancel (my |the |this |that )?order\b",
            r"\bcancel (it|this|that)\b",
            r"(can|could|may) i cancel\b",
            r"(can|could) (we|you) cancel\b",
            r"i want to cancel",
            r"please cancel",
            r"want to cancel",
            r"stop (the |my )?order",
            r"don't ship",
            r"do not ship",
            r"الغاء",
            r"إلغاء",
            r"الغي",
            r"ألغي",
            r"بدي الغي",
            r"بدي ألغي",
            r"cancel order",
            r"\bcancel\b",
        ],
        5.8,
    ),
    (
        "return_received",
        [
            # Past tense / already handed over ONLY — never "can i return it"
            r"i (already )?returned( it| them| the)?\b",
            r"\breturned it\b",
            r"\balready returned\b",
            r"gave it (back )?to (the )?delivery",
            r"delivery (took|picked|collected)",
            r"courier (took|picked|collected)",
            r"handed (it )?over",
            r"drop.?off (done|complete)",
            r"handed to (the )?(courier|delivery)",
            r"رجّعته",
            r"رجعته",
            r"رجعتها",
            r"سلّمته",
            r"سلمته للتوصيل",
            r"اخدوه",
            r"أخذوه",
        ],
        5.0,
    ),
    (
        "refund",
        [
            r"\brefund\b",
            r"money back",
            r"get my money",
            r"give me my money",
            r"can you refund",
            r"please refund",
            r"want a refund",
            r"refund my",
        ],
        4,
    ),
    (
        "return",
        [
            r"\breturn\b",
            r"send (it|them|something|this) back",
            r"\bexchange\b",
            r"send back",
            r"\b\d+\s*days?\b",
            r"can i return",
            r"can'?t return",
            r"cannot return",
            r"want to return",
            r"i want to return",
            r"\braj3",
            r"\barja3",
            r"\barje3",
            r"ارجع",
            r"أرجعه?",
            r"ارجعه",
            r"فيني\s*ارج",
            r"بدي\s*ارج",
            r"ممكن\s*ارج",
            r"مرتجع",
            r"إرجاع",
            r"ارجاع",
            r"بعد\s*\d+\s*يوم",
            r"بعد\s*٤٠",
            r"بعد\s*40",
            r"\d+\s*يوم",
            r"أقدر أرجع",
            r"اقدر ارجع",
            r"يمكنني الإ?رجاع",
            r"هل يمكنني",
        ],
        3.8,
    ),
    ("address", [r"\baddress\b", r"ship to", r"deliver to", r"change.*address"], 4),
    (
        "order",
        [
            r"\border\b",
            r"\btracking\b",
            r"\beta\b",
            r"\bpackage\b",
            r"\bparcel\b",
            r"\bshipment\b",
            r"\bshipping\b",
            r"\bshipped\b",
            r"\bcarrier\b",
            r"\bwarehouse\b",
            r"\bdelivery\b",
            r"in shipping",
            r"shipping status",
            r"delivery status",
            r"order status",
            # Price / total / paid
            r"how much (was|is|did|do).*(order|pay|i pay|i paid|cost|total|it cost)",
            r"(price|total|cost|amount) (of |for )?(my |the |this |that )?order",
            r"order (price|total|cost|amount|bill)",
            r"(my |the )?(order )?total\b",
            r"how much did i (pay|spend)",
            r"what did (it|the order|my order) cost",
            r"what('?s| is) the (price|total|cost|bill)",
            # Contents / what was ordered
            r"what (did|do) i (order|buy|get|purchase)",
            r"what('?s| is) in (my |the )?order",
            r"(items?|contents?|products?) (in |of |on )?(my |the )?order",
            r"what (was|is) (in |on )?(my |the )?order",
            r"tell me (about )?(my |the )?order",
            r"order details?",
            r"where.*(parcel|package|shipment|order|it|that)",
            r"where is it",
            r"where is that",
            r"where.*now",
            r"is it (shipped|shipping|delivered|on the way|moving)",
            r"has it (shipped|left|moved)",
            r"left the (hub|warehouse)",
            r"arriving",
            r"on the way",
            r"out for delivery",
            r"talabi",
            r"talabe",
            r"talabak",
            r"\bwein\b",
            r"\bwen\b",
            r"\bwayn\b",
            r"وين\s*طلب",
            r"وين\s*طلبي",
            r"وين\s*صار",
            r"وينو",
            r"بالشحن",
            r"انشحن",
            r"التتبع",
            r"قديش\s*(ال)?طلب",
            r"كم\s*دفعت",
            r"شو\s*طلبت",
            r"شو\s*في\s*(ال)?طلب",
            r"مجموع\s*(ال)?طلب",
            r"2adesh|addeesh|2addeesh",
            r"\bkam\b.*(talab|total|order)",
            r"wasal",
            r"\bordr\b",
            r"wher ",
            r"when it moves",
            r"sms me",
            r"text me",
            r"notify me",
        ],
        3.6,
    ),
    (
        "policy",
        [
            r"\bpolicy\b",
            r"how many( days| day)?",
            r"how long",
            r"how much( is| for| does| to)?",
            r"when can( i| we)?",
            r"could i\b",
            r"can i\b",
            r"is it possible",
            r"am i (still )?able",
            r"do you (allow|permit)",
            r"why (is|isn'?t|are|aren'?t|can'?t|does|doesn'?t|was|wasn'?t)\b",
            r"\bwhy\b.+\b(not|no|still|yet|confirmed|shipping|shipped|return|refund|address)\b",
            r"shipping (cost|time|take|takes|days)",
            r"return window",
            r"still (send|return|eligible)",
            r"بعد\s*\d+\s*يوم",
            r"كم يوم",
            r"قديش.*يوم",
            r"قدّ?يش",
            r"ليش",
            r"لماذا",
            r"ممكن",
            r"فيني",
            r"بقدر",
            r"اقدر",
            r"أقدر",
            r"\bb2der\b",
            r"\bba2der\b",
            r"\bfini\b",
            r"\bleish\b",
            r"\blesh\b",
            r"\blesh\b",
            r"\b2adesh\b",
            r"\b2addeesh\b",
            r"\bkam\b.+\byom\b",
        ],
        3.4,
    ),
    (
        "cart",
        [
            r"add (it |them |this |the .+ )?to (the )?cart",
            r"add .+ (into|to) (the )?cart",
            r"into (the )?cart",
            r"put .+ (in|into|to) (the )?cart",
            r"remove .+ from (the )?cart",
            r"delete .+ from (the )?cart",
            r"take .+ (off|from) (the )?cart",
            r"\breplace\b.+\b(with|for)\b",
            r"\bswap\b.+\b(with|for)\b",
            r"\bswitch\b.+\b(with|for)\b",
            r"remove .+\band\s+(add|put|replace)",
            r"\b(show|see|view|open|check)\s+(me\s+)?(my\s+)?cart\b",
            r"what('?s| is) in (my )?cart",
            r"\bmy cart\b",
            r"\bcart\b",
            r"draft order",
            r"checkout",
        ],
        5,
    ),
    (
        "vision_send",
        [
            r"send (me )?(photo|picture|pic|image)",
            r"show (me )?(the )?",
            r"photos? of",
            r"pictures? of",
            r"could you show",
            r"can you show",
            r"\bi want to see\b",
            r"\bwant to see\b",
            r"\blet me see\b",
            r"\bcan i see\b",
            r"warjini|farjini|warrini|رجيني|فرجيني",
        ],
        4.5,
    ),
    (
        "vision_colors",
        [
            r"other colou?rs?",
            r"what colou?rs?",
            r"which colou?rs?",
            r"come in",
            r"available colou?rs?",
            r"\bin (red|black|blue|green|navy|white|beige)\b",
            r"crimson",
            r"preferably.*(red|black|blue|green|navy)",
        ],
        4,
    ),
    (
        "vision_have",
        [
            r"do you (have|sell)",
            r"have this",
            r"sell this",
            r"is this available",
            r"in stock",
            r"if you stock",
            r"\b3ndak\b",
            r"\bandak\b",
            r"\b3indak\b",
            r"عندك",
            r"عندكم",
        ],
        4,
    ),
    (
        "vision_style",
        [
            r"complete the look",
            r"outfit",
            r"what goes with",
            r"go with",
            r"goes with",
            r"style me",
            r"pairing",
            r"match with",
            r"lookbook",
            r"similar",
            r"smart[- ]?casual",
            r"\bdinner\b",
            r"\bwedding\b",
            r"for a (casual|formal|sport)",
            r"what (else|more)",
            r"what do you have more",
            r"show me more",
            r"more (options?|items?|products?)",
            r"anything else",
            r"any other",
            r"شو كمان",
            r"شي تاني",
        ],
        4.5,
    ),
    ("vision_barcode", [r"\bbarcode\b", r"\bqr\b", r"\b\d{12,14}\b"], 4),
    ("vision_damage", [r"damage", r"broken", r"stained", r"torn", r"cracked"], 3.5),
]


def _norm(text: str) -> str:
    t = (text or "").strip().lower()
    t = t.replace("—", "-").replace("–", "-")
    return t


def _strip_routing_gloss(text: str) -> str:
    """Remove trailing '(english gloss)' added by multilingual normalize."""
    return re.sub(r"\s*\([^)]*\)\s*$", "", (text or "").strip())


def classify(text: str, *, has_media: bool, state: dict | None = None) -> IntentResult:
    state = state or {}
    low = _norm(text)
    bare = _norm(_strip_routing_gloss(text))
    scores: dict[str, float] = {}

    if GREET_ONLY.match(bare) or GREET_ONLY.match(low):
        return IntentResult(intents=["greeting"], scores={"greeting": 10}, is_greeting=True)

    if THANKS_CLOSE.match(bare) or THANKS_CLOSE.match(low):
        return IntentResult(intents=["thanks"], scores={"thanks": 10})

    if bare in AFFIRM or low in AFFIRM:
        return IntentResult(intents=["affirmation"], scores={"affirmation": 10}, is_affirmation=True)

    for intent, patterns, weight in PATTERNS:
        for pat in patterns:
            if re.search(pat, low, re.I):
                scores[intent] = max(scores.get(intent, 0), weight)
                break

    is_followup = False
    if state.get("last_candidates") and re.search(
        r"\b(the )?(black|red|blue|green|navy|white|beige|gray|grey|crimson)( one)?\b|"
        r"\band the\b|\bthat one\b|\bthis one\b|\bmore angles?\b|\bthose shoes\b|\bthose\b|"
        r"\b(see|show|send|view|open)\s+(me\s+)?(it|them|this|that)\b|"
        r"\b(i\s+)?(want|wanna|need|like)\s+to\s+(see|view|look)\b|"
        r"\b(can|could)\s+i\s+(see|look)\b|"
        r"\b(show|send|see)\s+(me\s+)?(a\s+)?(photo|picture|pic|image)s?\b|"
        r"\b(photos?|pictures?|pics?)\s+(of\s+)?(it|them|this|that)?\b|"
        r"\bit\b.*\b(photo|picture|see|show)\b|\b(photo|picture|see|show).*\bit\b|"
        r"warjini|farjini|warrini|رجيني|فرجيني|شوف|صور",
        low,
    ):
        scores["vision_followup"] = max(scores.get("vision_followup", 0), 7)
        is_followup = True

    # SMS offer: only pure affirmations — never steal "return it please" / cancel turns
    if state.get("offer_sms") or state.get("pending_action") == "sms_offer":
        affirm_only = low in AFFIRM or bool(
            re.match(
                r"^(yes|yeah|yep|sure|ok|okay|please|yes please|yes pls|eh|aywa|aiwa|yalla|tmam|na3am|نعم|أيوه|ايوا|إيه|اه)(\s+please)?[!?.\s]*$",
                low,
            )
        )
        wants_sms = bool(re.search(r"\b(sms|text me|message me|send (it|the )?text|رسالة|ابعت رسالة)\b", low))
        substantive_ask = bool(
            re.search(r"\b(return|cancel|refund|address|photo|ارجع|رجّع|الغي|استرجاع)\b", low)
        )
        if (affirm_only or wants_sms) and not substantive_ask:
            scores["affirmation"] = max(scores.get("affirmation", 0), 8)

    # Continue an in-progress return/refund without re-asking forever
    if state.get("pending_return_amount") is not None and re.search(
        r"refund|money|you should know|that|hayda|hayde|nafs|رجّع|ارجع|give me",
        low,
    ):
        scores["refund"] = max(scores.get("refund", 0), 6.5)

    # Pending conversational context: short answers must NOT fall through to catalog "not in store"
    pending_act = state.get("pending_action")
    pending_clarify = state.get("pending_clarify")
    in_return_flow = bool(
        state.get("pending_return_amount") is not None
        or state.get("pending_refund_amount") is not None
        or pending_act
        in {
            "pick_return_line",
            "await_shipping_return",
            "confirm_return",
            "await_refund_amount",
            "await_refund_item",
        }
    )
    # Color follow-up stays in vision; everything else under return flow → returns/refund
    if in_return_flow and pending_clarify != "which_color":
        amount_like = bool(re.search(r"\$?\d+(?:\.\d{1,2})?\b", low))
        item_like = bool(
            re.search(
                r"\b(sneaker|runner|tee|chino|blazer|tote|jacket|shoe|shoes|it|this|that|them|"
                r"the (black|red|blue|green|navy|white)( one)?|aura|sobbat|jazme|kabboot)\b|"
                r"حذاء|جزم|تي شيرت|جزدان",
                low,
            )
        )
        short_continue = bool(
            amount_like
            or item_like
            or re.search(
                r"refund|return|money|please|yes|ok|okay|sure|give|back|"
                r"رجّع|ارجع|استرجاع|مصري|ايوا|تمام",
                low,
            )
            or (len(low.split()) <= 4 and low and low not in AFFIRM and not GREET_ONLY.match(low))
        )
        if short_continue and not has_media:
            scores.pop("vision_send", None)
            scores.pop("vision_style", None)
            scores.pop("help", None)
            if pending_act == "pick_return_line" or (
                pending_act != "await_refund_amount"
                and item_like
                and state.get("pending_return_amount") is None
            ):
                scores["return"] = max(scores.get("return", 0), 7.2)
            else:
                scores["refund"] = max(scores.get("refund", 0), 7.2)

    # Pronoun cancel after an order turn ("can i cancel it?") must never fall to catalog help
    if re.search(r"\bcancel\b|الغي|ألغي|إلغاء|الغاء|alghi|elghi", low):
        scores["cancel"] = max(scores.get("cancel", 0), 5.8)
        if state.get("order_id"):
            scores["cancel"] = max(scores.get("cancel", 0), 6.5)

    if has_media:
        scores["vision_media"] = max(scores.get("vision_media", 0), 5)
        if not low.strip():
            scores["vision_ambiguous"] = 7

    product_hints = (
        "aura",
        "sneaker",
        "runner",
        "tee",
        "chino",
        "blazer",
        "jacket",
        "coat",
        "suit",
        "suits",
        "suite",
        "suites",
        "kabbout",
        "kabboot",
        "outerwear",
        "tote",
        "pulse",
        "jogger",
        "shoes",
        "shoe",
        "jazme",
        "jazmen",
        "jazma",
        "sobbat",
        "sababit",
        "kundara",
        "jzden",
        "jzdan",
        "jazden",
        "jazdan",
        "wallet",
        "tote",
        "bag",
        "lamp",
        "chair",
        "vase",
        "candle",
        "حذاء",
        "جزم",
        "جزمة",
        "جزمين",
        "جزدان",
        "محفظة",
        "كابوط",
    )
    # Don't pull catalog photos when the turn is about return/refund/order (or mid return flow)
    catalog_blocked = any(
        k in scores for k in ("order", "return", "refund", "refund_status", "address", "cancel")
    ) or (
        state.get("pending_return_amount") is not None
        or state.get("pending_refund_amount") is not None
        or state.get("pending_action")
        in {
            "pick_return_line",
            "await_shipping_return",
            "confirm_return",
            "await_refund_amount",
            "await_refund_item",
        }
    )
    if any(h in low for h in product_hints) and not catalog_blocked:
        if any(h in low for h in ("go with", "outfit", "dinner", "look", "pair")):
            scores["vision_style"] = max(scores.get("vision_style", 0), 4.2)
        else:
            scores["vision_send"] = max(scores.get("vision_send", 0), 2.8)

    # Any cart turn must not also dump catalog "we have X" (show/add/remove)
    if "cart" in scores and re.search(r"\bcart\b|checkout|draft order", low):
        scores["cart"] = max(scores.get("cart", 0), 8.5)
        for k in ("vision_send", "vision_style", "vision_have", "vision_colors", "vision_followup"):
            scores.pop(k, None)
        scores.pop("help", None)

    # Conversational "what more / what else" → style/browse, not a fake product name
    if re.search(
        r"\b(what|anything)\s+(else|more)\b|what do you have more|show me more|more options?",
        low,
    ):
        scores["vision_style"] = max(scores.get("vision_style", 0), 7.5)
        scores.pop("vision_send", None)
        scores.pop("help", None)

    # Sticky order follow-ups (status / shipping / price / contents) stay on orders.
    # Do not steal explicit refund asks ("how much is my refund?").
    if state.get("order_id") and not re.search(r"\b(refund|money back|استرجاع)\b", low) and re.search(
        r"\b(ship|shipping|shipped|tracking|eta|delivery|delivered|carrier|package|parcel|status|"
        r"where\s+is\s+it|where\s+is\s+that|where\s+now|on the way|in transit|"
        r"why\s+(isn'?t|is\s+not|hasn'?t|won'?t)|not\s+(shipping|shipped|moving|left)|"
        r"how much|price|total|cost|paid|pay|what did i|what('?s| is) in|"
        r"items?|contents?|details?)\b|"
        r"وين|صار|بالشحن|انشحن|التتبع|يوصل|وصل|وينو|ليش|قديش|كم دفعت|شو طلب|مجموع",
        low,
        re.I,
    ):
        scores["order"] = max(scores.get("order", 0), 8.0)
        for k in ("vision_send", "vision_style", "vision_have", "vision_colors", "vision_followup", "help"):
            scores.pop(k, None)

    # Order price / contents / "what did I order" — never leave as bare help or refund-status
    order_info = bool(
        re.search(
            r"how much (was|is|did|do).*(order|pay|i pay|i paid|cost|total|it cost)|"
            r"(price|total|cost|amount) (of |for )?(my |the |this |that )?order|"
            r"order (price|total|cost|amount|bill|details?)|"
            r"how much did i (pay|spend)|"
            r"what did (it|the order|my order) cost|"
            r"what('?s| is) the (price|total|cost|bill)|"
            r"what (did|do) i (order|buy|get|purchase)|"
            r"what('?s| is) in (my |the )?order|"
            r"(items?|contents?|products?) (in |of |on )?(my |the )?order|"
            r"قديش\s*(ال)?طلب|كم\s*دفعت|شو\s*طلبت|شو\s*في\s*(ال)?طلب|مجموع\s*(ال)?طلب|"
            r"(2adesh|addeesh|2addeesh).{0,12}(talab|order)|kam (el )?(total|talab)",
            low,
            re.I,
        )
    )
    if order_info:
        scores["order"] = max(scores.get("order", 0), 8.2)
        scores.pop("refund_status", None)
        scores.pop("help", None)
        # Don't let open-QA policy steal order totals
        if scores.get("policy", 0) < 8:
            scores.pop("policy", None)
        for k in ("vision_send", "vision_style", "vision_have", "vision_colors", "vision_followup"):
            scores.pop(k, None)

    # Bare "how much?" — refund only if a refund is pending; else order total when sticky
    if re.fullmatch(r"how much\??", low.strip()) or re.fullmatch(r"قديش\??", low.strip()):
        if state.get("pending_refund_amount") is not None or state.get("pending_return_amount") is not None:
            scores["refund_status"] = max(scores.get("refund_status", 0), 7.0)
            scores.pop("order", None)
        elif state.get("order_id"):
            scores["order"] = max(scores.get("order", 0), 8.0)
            scores.pop("refund_status", None)
            scores.pop("policy", None)

    # Open policy/eligibility questions should not fall through to bare catalog lookup.
    if re.search(
        r"\b(could i|can i|why|how many|how long|how much|when can|is it possible)\b|"
        r"ليش|قديش|ممكن|بقدر|أقدر|اقدر|فيني",
        low,
        re.I,
    ) and not order_info:
        scores["policy"] = max(scores.get("policy", 0), 3.8)
        # Keep returns/address/order if already scored higher; just block bare vision/help steal.
        for k in ("vision_send", "vision_style", "vision_have", "help"):
            if scores.get(k, 0) < 4:
                scores.pop(k, None)
        # General "how long does shipping take" is policy, not an order lookup.
        if re.search(r"how long.*ship|shipping take|delivery take", low, re.I):
            scores["policy"] = max(scores.get("policy", 0), 8.0)
            scores.pop("order", None)

    # Bare product-ish word ("suites", "ferrari") → catalog lookup, never dump help intro
    bare = re.sub(r"[^\w\u0600-\u06FF\s]", "", low).strip()
    if (
        not scores
        and bare
        and len(bare.split()) <= 3
        and not GREET_ONLY.match(bare)
        and not THANKS_CLOSE.match(bare)
        and bare not in AFFIRM
        and not catalog_blocked
        and not re.search(
            r"\b(what|more|else|other|have|you|do|thanks|thank|bye|why|how|could|can)\b|"
            r"ليش|قديش|ممكن",
            bare,
        )
    ):
        scores["vision_send"] = max(scores.get("vision_send", 0), 2.6)

    if not scores and has_media:
        scores["vision_media"] = 5
    if not scores:
        scores["help"] = 1

    ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)
    top = ranked[0][1]
    # Keep secondary asks (order+return, refund+address) — slightly looser than top-only
    intents = [k for k, v in ranked if v >= max(2.0, top * 0.45)]
    if not intents:
        intents = [ranked[0][0]]

    buckets: list[str] = []
    mapping = {
        "greeting": "greeting",
        "affirmation": "affirmation",
        "thanks": "thanks",
        "help": "help",
        "human": "human",
        "refund_status": "returns",
        "refund": "returns",
        "return": "returns",
        "return_received": "returns",
        "cancel": "cancel",
        "policy": "knowledge",
        "address": "address",
        "order": "orders",
        "cart": "cart",
        "vision_send": "vision",
        "vision_colors": "vision",
        "vision_have": "vision",
        "vision_style": "vision",
        "vision_barcode": "vision",
        "vision_damage": "vision",
        "vision_followup": "vision",
        "vision_media": "vision",
        "vision_ambiguous": "vision",
    }
    for i in intents:
        b = mapping.get(i, i)
        if b not in buckets:
            buckets.append(b)

    # Prefer returns over orders when refund_status won — but never for order price/contents
    if (
        "refund_status" in scores
        and scores["refund_status"] >= scores.get("order", 0)
        and not order_info
    ):
        buckets = [b for b in buckets if b != "orders"]
        if "returns" not in buckets:
            buckets.insert(0, "returns")

    return IntentResult(
        intents=buckets,
        scores=scores,
        is_followup=is_followup,
        is_affirmation="affirmation" in buckets,
        is_greeting="greeting" in buckets,
    )
