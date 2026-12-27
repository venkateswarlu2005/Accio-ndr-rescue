import re, unicodedata
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

STOP = {"stop", "unsubscribe", "opt out", "अभी बंद", "बंद करो", "நிறுத்து", "நிறுத்தவும்"}
ABUSE = ("idiot", "useless", "stupid", "moron", "bekaar", "pagal ho", "dimaag mat khao", "வீணா", "பயனற்றவர்கள்", "முட்டாள்", "बेकार", "बेवकूफ", "परेशान मत करो", "चूतिया")

def is_stop(text: str) -> bool:
    normalized = "".join(ch if (unicodedata.category(ch)[0] in {"L", "M", "N"} or ch.isspace()) else " " for ch in text.lower()).strip()
    normalized = re.sub(r"\s+", " ", normalized)
    return normalized in STOP or normalized.startswith("stop ")

def is_abusive(text: str) -> bool:
    low = text.lower()
    return any(re.search(r"(?<!\w)" + re.escape(word) + r"(?!\w)", low) for word in ABUSE)

def is_confirmation(text: str) -> bool:
    value = "".join(ch if (unicodedata.category(ch)[0] in {"L", "M", "N"} or ch.isspace()) else " " for ch in text.lower())
    value = re.sub(r"\s+", " ", value).strip()
    approved = {"yes", "yes please", "yeah", "yep", "haan", "haan sahi hai", "ha sahi", "theek hai", "हाँ", "हां", "हाँ सही है", "ஆம்", "சரி", "ஆமாம்", "ஆம் சரி"}
    return value in approved or re.match(r"^(?:yes|yeah|yep|haan|हाँ|हां|ஆம்|சரி)(?:\s|$)", value) is not None

def detect_language(text: str, fallback="en"):
    if re.search(r"[\u0B80-\u0BFF]", text): return "ta"
    if re.search(r"[\u0900-\u097F]", text): return "hi"
    low = text.lower()
    if any(x in low for x in ("haan", "nahi", "kal", "parso", "ghar", "chahiye", "theek", "bhai")): return "hinglish"
    if re.search(r"\b(tomorrow|today|morning|afternoon|evening|please|yes|yeah|address|pincode|house|flat|delivery|payment|online|cash|correct|near|landmark|want|switch)\b", low): return "en"
    return fallback if fallback in {"en", "hi", "hinglish", "ta"} else "en"

def localized(lang, key):
    messages = {
      "en": {"start_unavailable":"We couldn’t complete your delivery today. Would you like another attempt? Please share a preferred date (today to 3 days ahead) and slot: morning, afternoon, or evening.","start_address":"We couldn’t confirm the delivery address. Please share your house or flat number, street/locality, landmark, and pincode.","start_cod":"The delivery could not be completed. Would you like to pay online instead of cash?","start_refused":"We understand the delivery was declined. Would you like to confirm that you do not want this shipment?","start_future":"What date and delivery slot would work for you? Available slots are morning, afternoon, or evening.","ask":"Could you share the missing details so we can check what is possible?","invalid":"That date or slot is unavailable. Please choose today through the next 3 days (no Sunday), with morning, afternoon, or evening.","invalid_pin":"We can’t deliver to that pincode. Please share a serviceable pincode.","confirm":"Please confirm these details before I submit the request.","done":"Your request has been submitted to the delivery system.","rto":"We’ve recorded your decision and sent the shipment for return processing.","optout":"You’re opted out. We won’t send further messages.","abuse":"I’m sorry this has been frustrating. I’ll pass this to our operations team for help.","reminder":"Just checking in: would you still like help with this delivery?","human":"This conversation is with our operations team now. They’ll follow up here."},
      "en": {"start_unavailable":"We couldn’t complete your delivery today. Would you like another attempt? Please share a preferred date (today to 3 days ahead) and slot: morning, afternoon, or evening.","start_address":"We couldn’t confirm the delivery address. Please share your house or flat number, street/locality, landmark, and pincode.","start_cod":"The delivery could not be completed. Would you like to pay online instead of cash?","start_refused":"We understand the delivery was declined. Would you like to confirm that you do not want this shipment?","start_future":"What date and delivery slot would work for you? Available slots are morning, afternoon, or evening.","ask":"Could you share the missing details so we can check what is possible?","invalid":"That date or slot is unavailable. Please choose today through the next 3 days (no Sunday), with morning, afternoon, or evening.","invalid_pin":"We can’t deliver to that pincode. Please share a serviceable pincode.","confirm":"Please confirm these details before I submit the request.","done":"Your request has been submitted to the delivery system.","rto":"We’ve recorded your decision and sent the shipment for return processing.","optout":"You’re opted out. We won’t send further messages.","abuse":"I’m sorry this has been frustrating. I’ll pass this to our operations team for help.","no_promise":"We can’t offer a discount or refund. I can help arrange another delivery attempt or record a return. Which would you prefer?","redirect":"I can help with this delivery. Would you like to choose another delivery date, correct the address, or switch to online payment?","reminder":"Just checking in: would you still like help with this delivery?","human":"This conversation is with our operations team now. They’ll follow up here."},
      "hi": {"start_unavailable":"आज डिलीवरी नहीं हो पाई। क्या आप दोबारा डिलीवरी चाहते हैं? कृपया तारीख और समय बताएं: सुबह, दोपहर या शाम।","start_address":"डिलीवरी पता पूरा नहीं है। कृपया मकान/फ्लैट नंबर, सड़क या इलाका, लैंडमार्क और पिनकोड भेजें।","start_cod":"डिलीवरी पूरी नहीं हो सकी। क्या आप कैश की जगह ऑनलाइन भुगतान करना चाहेंगे?","start_refused":"हम समझते हैं कि डिलीवरी लेने से मना किया गया। क्या आप इस शिपमेंट को वापस भेजने की पुष्टि करते हैं?","start_future":"कृपया डिलीवरी की तारीख और समय बताएं: सुबह, दोपहर या शाम।","ask":"कृपया बाकी जानकारी भी भेजें ताकि हम जांच सकें।","invalid":"यह तारीख या समय उपलब्ध नहीं है। आज से अगले 3 दिनों में (रविवार छोड़कर) सुबह, दोपहर या शाम चुनें।","invalid_pin":"इस पिनकोड पर डिलीवरी उपलब्ध नहीं है। कृपया दूसरा पिनकोड भेजें।","confirm":"क्या आप इन विवरणों की पुष्टि करते हैं?","done":"आपका अनुरोध डिलीवरी सिस्टम में भेज दिया गया है।","rto":"आपका निर्णय दर्ज कर शिपमेंट वापसी के लिए भेज दिया गया है।","optout":"आपको संदेशों से बाहर कर दिया गया है। अब कोई संदेश नहीं भेजा जाएगा।","abuse":"माफ़ कीजिए कि आपको परेशानी हुई। मैं यह मामला हमारी टीम को दे रहा हूँ।","reminder":"क्या आप अभी भी इस डिलीवरी में मदद चाहते हैं?","human":"यह बातचीत अब हमारी ऑपरेशन टीम संभालेगी।"},
      "hinglish": {"start_unavailable":"Aaj delivery nahi ho paayi. Kya aap reattempt chahenge? Date aur slot bata dein: morning, afternoon ya evening.","start_address":"Delivery address confirm nahi hua. House/flat number, street/locality, landmark aur pincode bhej dein.","start_cod":"Delivery nahi ho paayi. Kya aap cash ke bajay online payment karna chahenge?","start_refused":"Samajh gaye. Kya aap confirm karte hain ki shipment wapas bhejna hai?","start_future":"Kaunsi date aur slot theek rahega? Morning, afternoon ya evening.","ask":"Please baaki details bhi bhej dein, hum check karenge.","invalid":"Yeh date ya slot available nahi hai. Aaj se agle 3 din mein (Sunday nahi), morning, afternoon ya evening chunein.","invalid_pin":"Is pincode par delivery available nahi hai. Koi doosra pincode bhej dein.","confirm":"Kya aap in details ko confirm karte hain?","done":"Aapka request delivery system mein bhej diya gaya hai.","rto":"Aapka decision record karke shipment return ke liye bhej diya hai.","optout":"Aap opt out ho gaye hain. Ab koi message nahi bheja jayega.","abuse":"Sorry aapko dikkat hui. Main yeh case operations team ko de raha hoon.","reminder":"Kya aap abhi bhi delivery mein help chahenge?","human":"Ab yeh conversation operations team sambhalegi."},
      "ta": {"start_unavailable":"இன்று விநியோகம் செய்ய முடியவில்லை. மீண்டும் முயற்சி செய்ய வேண்டுமா? தேதி மற்றும் காலை, மதியம் அல்லது மாலை நேரத்தைத் தெரிவிக்கவும்.","start_address":"விநியோக முகவரியை உறுதிப்படுத்த முடியவில்லை. வீட்டு எண், தெரு/பகுதி, அடையாளம் மற்றும் அஞ்சல் குறியீட்டை அனுப்பவும்.","start_cod":"விநியோகம் முடியவில்லை. ரொக்கத்திற்குப் பதிலாக ஆன்லைனில் செலுத்த விரும்புகிறீர்களா?","start_refused":"விநியோகத்தைப் பெற விரும்பவில்லை என்பதை உறுதிப்படுத்துகிறீர்களா?","start_future":"உங்களுக்கு ஏற்ற தேதி மற்றும் காலை, மதியம் அல்லது மாலை நேரத்தைத் தெரிவிக்கவும்.","ask":"சரிபார்க்க மீதமுள்ள விவரங்களையும் அனுப்பவும்.","invalid":"இன்று முதல் 3 நாட்களுக்குள் (ஞாயிறு தவிர) காலை, மதியம் அல்லது மாலை தேர்வு செய்யவும்.","invalid_pin":"இந்த அஞ்சல் குறியீட்டில் விநியோகம் இல்லை. வேறு குறியீட்டை அனுப்பவும்.","confirm":"இந்த விவரங்களை உறுதிப்படுத்துகிறீர்களா?","done":"உங்கள் கோரிக்கை விநியோக அமைப்பிற்கு அனுப்பப்பட்டது.","rto":"உங்கள் முடிவு பதிவு செய்யப்பட்டு திருப்பி அனுப்பும் செயல்முறைக்கு அனுப்பப்பட்டது.","optout":"செய்திகள் நிறுத்தப்பட்டன. இனி செய்தி அனுப்பமாட்டோம்.","abuse":"உங்களுக்கு ஏற்பட்ட சிரமத்திற்கு மன்னிக்கவும். இதை எங்கள் குழுவிடம் ஒப்படைக்கிறேன்.","reminder":"இந்த விநியோகத்திற்கு இன்னும் உதவி வேண்டுமா?","human":"இந்த உரையாடலை எங்கள் செயல்பாட்டுக் குழு தொடரும்."}}
    return messages.get(lang, messages["en"]).get(key, messages["en"].get(key, ""))

CONCISE_MESSAGES = {
    "en": {
        "start_unavailable": "Would you like another delivery attempt? Share a date within 3 days and a morning, afternoon, or evening slot.",
        "start_address": "Send your house or flat, street, landmark, and six-digit pincode.",
        "start_cod": "Would you like to pay online instead of cash?",
        "start_refused": "Do you want to refuse this delivery and return the shipment?",
        "start_future": "Which date and slot work: morning, afternoon, or evening?",
        "ask": "Please share the missing details.",
        "confirm": "Reply yes to confirm these details.",
    },
    "hi": {
        "start_unavailable": "क्या आप डिलीवरी फिर से मंगवाना चाहेंगे? अगले 3 दिनों में तारीख और सुबह, दोपहर या शाम का स्लॉट बताएं।",
        "start_address": "घर या फ्लैट नंबर, सड़क, लैंडमार्क और 6 अंकों का पिनकोड भेजें।",
        "start_cod": "क्या आप नकद की जगह ऑनलाइन भुगतान करना चाहेंगे?",
        "start_refused": "क्या आप डिलीवरी लेने से मना करके पार्सल वापस भेजना चाहते हैं?",
        "start_future": "कौन सी तारीख और स्लॉट ठीक रहेगा: सुबह, दोपहर या शाम?",
        "ask": "कृपया बाकी जानकारी भेजें।",
        "confirm": "पुष्टि के लिए हाँ लिखें।",
    },
    "hinglish": {
        "start_unavailable": "Delivery dobara chahiye? Agle 3 din mein date aur morning, afternoon ya evening slot batayein.",
        "start_address": "House ya flat number, street, landmark aur 6 digit pincode bhejein.",
        "start_cod": "Cash ki jagah online payment karna chahenge?",
        "start_refused": "Kya aap delivery lene se mana karke parcel return karna chahte hain?",
        "start_future": "Kaunsi date aur slot theek rahega: morning, afternoon ya evening?",
        "ask": "Please baaki details bhejein.",
        "confirm": "Confirm karne ke liye yes likhein.",
    },
    "ta": {
        "start_unavailable": "மீண்டும் விநியோகம் வேண்டுமா? அடுத்த 3 நாட்களில் தேதியையும் காலை, மதியம் அல்லது மாலை நேரத்தையும் தெரிவிக்கவும்.",
        "start_address": "வீட்டு எண், தெரு, அடையாள இடம், 6 இலக்க அஞ்சல் குறியீட்டை அனுப்பவும்.",
        "start_cod": "பணமாகச் செலுத்துவதற்குப் பதிலாக இணையத்தில் செலுத்த விரும்புகிறீர்களா?",
        "start_refused": "இந்த விநியோகத்தை மறுத்து, பார்சலைத் திருப்பி அனுப்ப விரும்புகிறீர்களா?",
        "start_future": "எந்த தேதி மற்றும் நேரம் வசதியாக இருக்கும்: காலை, மதியம் அல்லது மாலை?",
        "ask": "மீதமுள்ள விவரங்களை அனுப்பவும்.",
        "confirm": "உறுதிப்படுத்த ஆம் என்று பதிலளிக்கவும்.",
    },
}

PROFESSIONAL_PREFIX = {
    "en": "Hello. ",
    "hi": "नमस्ते। ",
    "hinglish": "Namaste. ",
    "ta": "வணக்கம். ",
}

def brand_message(lang: str, key: str, policy: dict) -> str:
    tone = policy.get("tone", "warm")
    text = CONCISE_MESSAGES.get(lang, {}).get(key) if tone == "concise" else None
    if not text:
        text = localized(lang, key)
    if tone == "professional" and (key.startswith("start_") or key in {"ask", "confirm"}):
        text = PROFESSIONAL_PREFIX.get(lang, "") + text
    if key.startswith("start_"):
        greeting = (policy.get("greetings") or {}).get(lang, "").strip()
        if greeting:
            text = f"{greeting} {text}"
    return text

def is_negative(text: str) -> bool:
    value = "".join(ch if (unicodedata.category(ch)[0] in {"L", "M", "N"} or ch.isspace()) else " " for ch in text.lower())
    value = re.sub(r"\s+", " ", value).strip()
    negatives = {"no", "nope", "nahi", "nahin", "not correct", "illa", "இல்லை", "नहीं", "नही"}
    return value in negatives or re.match(r"^(?:no|nope|nahi|nahin|नहीं|नही|இல்லை)(?:\s|$)", value) is not None

def extract_address(text: str, city: str):
    pin = re.search(r"\b(\d{6})\b", text)
    landmark = ""
    body = text
    # Landmark may precede or follow the landmark name in English, Hindi, Hinglish, and Tamil.
    lm = re.search(r"(?:near|landmark|निकट|पास|பக்கம்|அருகில்)\s+(.+?)(?:,|\s+pincode|\s+pin|$)", text, re.I)
    trailing = re.search(r"(.+?)\s+(?:ke paas|के पास|அருகில்)(?=,|\s|$)", text, re.I)
    if lm:
        landmark = lm.group(1).strip()
        body = text[:lm.start()].rstrip(" ,") + text[lm.end():]
    elif trailing:
        prefix = trailing.group(1)
        pieces = prefix.rsplit(",", 1)
        landmark = pieces[-1].strip()
        body = (pieces[0] if len(pieces) > 1 else "") + text[trailing.end():]
    explicit = re.search(r",\s*landmark\s+(.+?)(?=,\s*(?:\d{6}|pincode|pin)|$)", body, re.I)
    if explicit:
        landmark = explicit.group(1).strip(); body = body[:explicit.start()] + body[explicit.end():]
    body = re.sub(r"\b(?:pincode|pin|பின்கோடு)\s*[:#-]?\s*\d{5,6}\b", "", body, flags=re.I)
    body = re.sub(r"\b\d{5,6}\b", "", body).strip(" ,.;")
    for prefix in (r"the address is wrong\.?\s*", r"address[: ]*", r"it is\s*", r"full address[: ]*", r"house no is missing\.?\s*"):
        body = re.sub(r"^"+prefix, "", body, flags=re.I).strip(" ,")
    body = re.sub(r"^(?:முகவரி தவறு\.?\s*|புதுப்பிக்கப்பட்ட முகவரி[: ]*)", "", body).strip(" ,")
    body = re.sub(r"^(?:पता गलत है[।.]?\s*)", "", body).strip(" ,")
    return {"line1": body, "landmark": landmark, "pincode": pin.group(1) if pin else "", "city": city}

def extract_reattempt(text: str):
    low = text.lower(); offset = 0
    if any(x in low for x in ("day after tomorrow", "parso", "परसों", "மறுநாள்")): offset = 2
    elif any(x in low for x in ("tomorrow", "kal", "कल", "நாளை")): offset = 1
    elif any(x in low for x in ("today", "aaj", "आज", "இன்று")): offset = 0
    else:
        m = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", text)
        if m:
            try: offset = (date.fromisoformat(m.group(1)) - datetime.now(ZoneInfo("Asia/Kolkata")).date()).days
            except ValueError: return None
        else: return None
    slot = next((s for s in ("morning", "afternoon", "evening") if s in low), None)
    if not slot:
        if any(x in low for x in ("subah", "सुबह", "காலை")): slot = "morning"
        elif any(x in low for x in ("dopahar", "दोपहर", "மதியம்")): slot = "afternoon"
        elif any(x in low for x in ("shaam", "शाम", "மாலை")): slot = "evening"
    return (offset, slot) if slot else None

def valid_reattempt(offset):
    if offset is None or offset < 0 or offset > 3: return None
    chosen = datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=offset)
    if chosen.weekday() == 6: return None
    return chosen.isoformat()
