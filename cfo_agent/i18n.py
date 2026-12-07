"""Regional-language chat: Hindi, Punjabi and Bengali alongside English.

Two jobs, both used by the offline analyst (Claude handles languages natively when it is switched on):
1. ``to_english``: map finance words in a native-script question to the English words the router understands.
2. ``T``: answer templates in each language. Figures, $ amounts, period names and account names stay as they are,
   which is also how finance teams in India usually talk about them.
"""
from __future__ import annotations

import re
import unicodedata

LANGS = {"en": "English", "hi": "हिन्दी", "pa": "ਪੰਜਾਬੀ", "bn": "বাংলা"}
_SCRIPTS = {"hi": (0x0900, 0x097F), "pa": (0x0A00, 0x0A7F), "bn": (0x0980, 0x09FF)}
_DIGITS = {ord(c): str(i) for base in ("०", "੦", "০") for i, c in enumerate(chr(ord(base) + k) for k in range(10))}


def _n(s: str) -> str:
    return unicodedata.normalize("NFC", s)


def detect(text: str) -> str:
    """Language of a question from its script (Devanagari, Gurmukhi, Bengali); English otherwise."""
    counts = {k: sum(lo <= ord(ch) <= hi for ch in text) for k, (lo, hi) in _SCRIPTS.items()}
    best = max(counts, key=counts.get)
    return best if counts[best] else "en"


def norm_lang(lang: str | None, text: str = "") -> str:
    """The language to answer in: an explicit Hindi/Punjabi/Bengali choice wins, else the question's script decides."""
    lang = (lang or "").lower()[:2]
    return lang if lang in ("hi", "pa", "bn") else detect(text)


# Native phrase -> English words the router looks for. Longest phrases are replaced first.
_LETTERS = {"hi": "ए बी सी डी ई", "pa": "ਏ ਬੀ ਸੀ ਡੀ ਈ", "bn": "এ বি সি ডি ই"}
_MONTHS = {
    "hi": "जनवरी फ़रवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर",
    "pa": "ਜਨਵਰੀ ਫਰਵਰੀ ਮਾਰਚ ਅਪ੍ਰੈਲ ਮਈ ਜੂਨ ਜੁਲਾਈ ਅਗਸਤ ਸਤੰਬਰ ਅਕਤੂਬਰ ਨਵੰਬਰ ਦਸੰਬਰ",
    "bn": "জানুয়ারি ফেব্রুয়ারি মার্চ এপ্রিল মে জুন জুলাই আগস্ট সেপ্টেম্বর অক্টোবর নভেম্বর ডিসেম্বর",
}
_EN_MONTHS = "january february march april may june july august september october november december".split()
_WORDS = {
    "hi": {
        "बिक्री की लागत": "cost of sales", "सेल्स की लागत": "cost of sales", "सीधी लागत": "cost of sales",
        "राजस्व": "revenue", "रेवेन्यू": "revenue", "आमदनी": "revenue", "कमाई": "revenue", "बिक्री": "revenue", "आय": "revenue",
        "ऑपरेटिंग खर्च": "operating expenses", "परिचालन व्यय": "operating expenses", "ओवरहेड": "overheads",
        "खर्चे": "overheads", "खर्च": "overheads", "ख़र्च": "overheads", "व्यय": "overheads",
        "सकल लाभ": "gross profit", "ग्रॉस प्रॉफिट": "gross profit", "शुद्ध लाभ": "net profit", "सकल मार्जिन": "gross margin",
        "शुद्ध मार्जिन": "net margin", "मुनाफ़ा": "profit", "मुनाफा": "profit", "प्रॉफिट": "profit", "लाभ": "profit",
        "मार्जिन": "net margin",
        "क्यों": " why ", "किस वजह": " why ", "कारण": " why ", "किसने बढ़ाया": " drove ", "बढ़ाया": " drove ", "बढ़ाई": " drove ", "घटाया": " drove ",
        "पिछली तिमाही": " last quarter ", "तिमाही": " quarter ", "पिछले महीने": " last month ", "पिछला महीना": " last month ",
        "महीने": " month ", "महीना": " month ", "पिछले साल": " last year ", "पिछले वर्ष": " last year ", "पिछला साल": " last year ",
        "ग्राहकों": " customers ", "ग्राहक": " customer ", "कंपनियों": " which company ", "कंपनी": " company ",
        "असामान्य": " unusual ", "अजीब": " unusual ", "गड़बड़": " unusual ", "वीडियो": " video ", "रुझान": " trend ", "ट्रेंड": " trend ",
        "मार्केटिंग": " marketing ", "विज्ञापन": " marketing ", "वेतन": " employee costs ", "सैलरी": " employee costs ",
        "कर्मचारी": " employee costs ", "किराया": " occupancy ", "यात्रा": " travel ",
    },
    "pa": {
        "ਵਿਕਰੀ ਦੀ ਲਾਗਤ": "cost of sales", "ਸਿੱਧੀ ਲਾਗਤ": "cost of sales",
        "ਆਮਦਨ": "revenue", "ਮਾਲੀਆ": "revenue", "ਰੈਵੇਨਿਊ": "revenue", "ਕਮਾਈ": "revenue", "ਵਿਕਰੀ": "revenue",
        "ਓਪਰੇਟਿੰਗ ਖਰਚ": "operating expenses", "ਓਵਰਹੈੱਡ": "overheads", "ਖ਼ਰਚੇ": "overheads", "ਖਰਚੇ": "overheads",
        "ਖ਼ਰਚ": "overheads", "ਖਰਚ": "overheads", "ਖਰਚਾ": "overheads",
        "ਕੁੱਲ ਮੁਨਾਫ਼ਾ": "gross profit", "ਸ਼ੁੱਧ ਮੁਨਾਫ਼ਾ": "net profit", "ਮੁਨਾਫ਼ਾ": "profit", "ਮੁਨਾਫਾ": "profit", "ਲਾਭ": "profit",
        "ਮਾਰਜਿਨ": "net margin",
        "ਕਿਉਂ": " why ", "ਕਾਰਨ": " why ", "ਵਧਾਇਆ": " drove ", "ਵਧਾਈ": " drove ", "ਘਟਾਇਆ": " drove ", "ਪਿਛਲੀ ਤਿਮਾਹੀ": " last quarter ", "ਤਿਮਾਹੀ": " quarter ",
        "ਪਿਛਲੇ ਮਹੀਨੇ": " last month ", "ਮਹੀਨੇ": " month ", "ਮਹੀਨਾ": " month ", "ਪਿਛਲੇ ਸਾਲ": " last year ",
        "ਗਾਹਕਾਂ": " customers ", "ਗਾਹਕ": " customer ", "ਕੰਪਨੀਆਂ": " which company ", "ਕੰਪਨੀ": " company ",
        "ਅਸਾਧਾਰਨ": " unusual ", "ਅਜੀਬ": " unusual ", "ਵੀਡੀਓ": " video ", "ਰੁਝਾਨ": " trend ",
        "ਮਾਰਕੀਟਿੰਗ": " marketing ", "ਤਨਖ਼ਾਹ": " employee costs ", "ਤਨਖਾਹ": " employee costs ", "ਕਿਰਾਇਆ": " occupancy ",
        "ਯਾਤਰਾ": " travel ",
    },
    "bn": {
        "বিক্রয়ের খরচ": "cost of sales", "বিক্রির খরচ": "cost of sales", "সরাসরি খরচ": "cost of sales",
        "রাজস্ব": "revenue", "রেভিনিউ": "revenue", "বিক্রি": "revenue", "আয়": "revenue",
        "অপারেটিং খরচ": "operating expenses", "ওভারহেড": "overheads", "খরচ": "overheads", "ব্যয়": "overheads",
        "মোট মুনাফা": "gross profit", "নিট মুনাফা": "net profit", "মুনাফা": "profit", "লাভ": "profit", "মার্জিন": "net margin",
        "কেন": " why ", "কারণ": " why ", "বাড়িয়েছে": " drove ", "বাড়াল": " drove ", "কমিয়েছে": " drove ", "গত ত্রৈমাসিক": " last quarter ", "গত কোয়ার্টার": " last quarter ",
        "ত্রৈমাসিক": " quarter ", "গত মাসে": " last month ", "গত মাস": " last month ", "মাসে": " month ", "মাস": " month ",
        "গত বছরের": " last year ", "গত বছর": " last year ", "গ্রাহকদের": " customers ", "গ্রাহক": " customer ",
        "কোম্পানিগুলো": " which company ", "কোম্পানি": " company ", "অস্বাভাবিক": " unusual ", "ভিডিও": " video ",
        "প্রবণতা": " trend ", "মার্কেটিং": " marketing ", "বেতন": " employee costs ", "ভাড়া": " occupancy ", "ভ্রমণ": " travel ",
    },
}


def to_english(q: str, lang: str) -> str:
    """Rewrite a native-script question into router English; the result is only parsed, never shown."""
    if lang == "en":
        return q
    s = _n(q).translate(_DIGITS)
    for i, m in enumerate(_MONTHS[lang].split()):
        s = s.replace(_n(m), f" {_EN_MONTHS[i]} ")
    for letter, en in zip(_LETTERS[lang].split(), "abcde"):
        s = re.sub(_n(r"(कंपनी|ਕੰਪਨੀ|কোম্পানি)\s*" + letter), f" company {en} ", s)
    for k in sorted(_WORDS[lang], key=len, reverse=True):
        s = s.replace(_n(k), f" {_WORDS[lang][k]} ")
    return re.sub(r"\s+", " ", s).strip()


# ------------------------------------------------------------------ answer templates
_T = {
    "en": {
        "vs": "vs", "rose": "rose", "fell": "fell",
        "drivers_title": "**{title} {verb} {delta} to {cur}** ({p} vs {c})",
        "drivers_head": "| Driver | Change | % | Share of change", "margin_head": " | Margin impact |",
        "drill": "Drill-down of **{name}**: ", "which_company": "Which company: ", "by_company": "By company: ",
        "commentary": "**Management commentary:** ",
        "no_commentary": "_The numbers show what moved, not why. No management reason is recorded for this period yet._",
        "bridge": "**{metric} moved from {a} to {b}** ({p} vs {c})",
        "kpi_head": "| Measure | This period | Previous | Change |", "kpi_title": "**{co}: {p} vs {c}**",
        "ask_why": "Ask *why* (e.g. \"what drove overheads?\") to see what is behind a number.",
        "anom_title": "**Unusual movements, {p} vs {c}**",
        "anom_line": "- **{g}** {pct} ({delta}), when it usually moves {typ} at this time of year ({adv}). Management to confirm the reason.",
        "adverse": "bad for profit", "favourable": "good for profit",
        "anom_none": "- Nothing unusual compared with the same period in previous years.",
        "trend_title": "**{who}: {metric} over the last {n} {grain}**", "trend_head": "| Period | Value |",
        "grain_quarter": "quarters", "grain_month": "months",
        "rank": "**{metric} in {p} ranks {rank} of {of} {grain}.**", "rank_hl": "- Highest: {h}; lowest: {l}.",
        "video": "**Making your video** for {p}. It will appear under Video briefings in about a minute.",
        "video_custom": "**Making your custom video** for {p}, with {n} chapters, one per point:",
        "video_custom_how": "Each chapter uses the real figures behind your point. It opens in the video player when ready.",
        "video_ready": "New videos are made in the full version, so I've opened the closest ready-made briefing for you.",
        "error": "I couldn't answer that: {ex}",
    },
    "hi": {
        "vs": "बनाम", "rose": "बढ़कर", "fell": "घटकर",
        "drivers_title": "**{title} {delta} {verb} {cur} हो गया** ({p} बनाम {c})",
        "drivers_head": "| मुख्य कारण | बदलाव | % | बदलाव में हिस्सा", "margin_head": " | मार्जिन पर असर |",
        "drill": "**{name}** का ब्योरा: ", "which_company": "किस कंपनी से: ", "by_company": "कंपनी के अनुसार: ",
        "commentary": "**प्रबंधन की टिप्पणी:** ",
        "no_commentary": "_आँकड़े बताते हैं कि क्या बदला, पर क्यों बदला यह नहीं। इस अवधि के लिए प्रबंधन का कोई कारण अभी दर्ज नहीं है।_",
        "bridge": "**{metric} {a} से बदलकर {b} हुआ** ({p} बनाम {c})",
        "kpi_head": "| मापदंड | इस अवधि | पिछली अवधि | बदलाव |", "kpi_title": "**{co}: {p} बनाम {c}**",
        "ask_why": "किसी आँकड़े की वजह जानने के लिए *क्यों* पूछें (जैसे \"खर्च क्यों बढ़ा?\")।",
        "anom_title": "**असामान्य बदलाव, {p} बनाम {c}**",
        "anom_line": "- **{g}** {pct} ({delta}), जबकि साल के इस समय आमतौर पर {typ} होता है ({adv})। प्रबंधन कारण की पुष्टि करे।",
        "adverse": "मुनाफ़े के लिए बुरा", "favourable": "मुनाफ़े के लिए अच्छा",
        "anom_none": "- पिछले वर्षों की इसी अवधि की तुलना में कुछ भी असामान्य नहीं है।",
        "trend_title": "**{who}: पिछली {n} {grain} में {metric}**", "trend_head": "| अवधि | मूल्य |",
        "grain_quarter": "तिमाहियों", "grain_month": "महीनों",
        "rank": "**{p} में {metric} {of} {grain} में {rank}वें स्थान पर है।**", "rank_hl": "- सबसे ऊँचा: {h}; सबसे नीचा: {l}।",
        "video": "**आपका वीडियो बन रहा है:** {p}। यह लगभग एक मिनट में वीडियो ब्रीफ़िंग में दिखेगा।",
        "video_custom": "**आपका कस्टम वीडियो बन रहा है:** {p}, {n} अध्याय, हर बिंदु पर एक:",
        "video_custom_how": "हर अध्याय आपके बिंदु के पीछे के असली आँकड़े दिखाता है। तैयार होते ही यह वीडियो प्लेयर में खुलेगा।",
        "video_ready": "नए वीडियो पूरे संस्करण में बनते हैं, इसलिए मैंने आपके लिए सबसे नज़दीकी तैयार ब्रीफ़िंग खोल दी है।",
        "error": "मैं इसका उत्तर नहीं दे सका: {ex}",
    },
    "pa": {
        "vs": "ਬਨਾਮ", "rose": "ਵਧ ਕੇ", "fell": "ਘਟ ਕੇ",
        "drivers_title": "**{title} {delta} {verb} {cur} ਹੋ ਗਿਆ** ({p} ਬਨਾਮ {c})",
        "drivers_head": "| ਮੁੱਖ ਕਾਰਨ | ਬਦਲਾਅ | % | ਬਦਲਾਅ ਵਿੱਚ ਹਿੱਸਾ", "margin_head": " | ਮਾਰਜਿਨ 'ਤੇ ਅਸਰ |",
        "drill": "**{name}** ਦਾ ਵੇਰਵਾ: ", "which_company": "ਕਿਹੜੀ ਕੰਪਨੀ ਤੋਂ: ", "by_company": "ਕੰਪਨੀ ਅਨੁਸਾਰ: ",
        "commentary": "**ਪ੍ਰਬੰਧਨ ਦੀ ਟਿੱਪਣੀ:** ",
        "no_commentary": "_ਅੰਕੜੇ ਦੱਸਦੇ ਹਨ ਕਿ ਕੀ ਬਦਲਿਆ, ਪਰ ਕਿਉਂ ਬਦਲਿਆ ਇਹ ਨਹੀਂ। ਇਸ ਮਿਆਦ ਲਈ ਪ੍ਰਬੰਧਨ ਦਾ ਕੋਈ ਕਾਰਨ ਅਜੇ ਦਰਜ ਨਹੀਂ ਹੈ।_",
        "bridge": "**{metric} {a} ਤੋਂ ਬਦਲ ਕੇ {b} ਹੋਇਆ** ({p} ਬਨਾਮ {c})",
        "kpi_head": "| ਮਾਪ | ਇਸ ਮਿਆਦ | ਪਿਛਲੀ ਮਿਆਦ | ਬਦਲਾਅ |", "kpi_title": "**{co}: {p} ਬਨਾਮ {c}**",
        "ask_why": "ਕਿਸੇ ਅੰਕੜੇ ਦਾ ਕਾਰਨ ਜਾਣਨ ਲਈ *ਕਿਉਂ* ਪੁੱਛੋ (ਜਿਵੇਂ \"ਖਰਚ ਕਿਉਂ ਵਧਿਆ?\")।",
        "anom_title": "**ਅਸਾਧਾਰਨ ਬਦਲਾਅ, {p} ਬਨਾਮ {c}**",
        "anom_line": "- **{g}** {pct} ({delta}), ਜਦਕਿ ਸਾਲ ਦੇ ਇਸ ਸਮੇਂ ਆਮ ਤੌਰ 'ਤੇ {typ} ਹੁੰਦਾ ਹੈ ({adv})। ਪ੍ਰਬੰਧਨ ਕਾਰਨ ਦੀ ਪੁਸ਼ਟੀ ਕਰੇ।",
        "adverse": "ਮੁਨਾਫ਼ੇ ਲਈ ਮਾੜਾ", "favourable": "ਮੁਨਾਫ਼ੇ ਲਈ ਚੰਗਾ",
        "anom_none": "- ਪਿਛਲੇ ਸਾਲਾਂ ਦੀ ਇਸੇ ਮਿਆਦ ਦੇ ਮੁਕਾਬਲੇ ਕੁਝ ਵੀ ਅਸਾਧਾਰਨ ਨਹੀਂ ਹੈ।",
        "trend_title": "**{who}: ਪਿਛਲੀਆਂ {n} {grain} ਵਿੱਚ {metric}**", "trend_head": "| ਮਿਆਦ | ਮੁੱਲ |",
        "grain_quarter": "ਤਿਮਾਹੀਆਂ", "grain_month": "ਮਹੀਨਿਆਂ",
        "rank": "**{p} ਵਿੱਚ {metric} {of} {grain} ਵਿੱਚੋਂ {rank}ਵੇਂ ਸਥਾਨ 'ਤੇ ਹੈ।**", "rank_hl": "- ਸਭ ਤੋਂ ਉੱਚਾ: {h}; ਸਭ ਤੋਂ ਨੀਵਾਂ: {l}।",
        "video": "**ਤੁਹਾਡੀ ਵੀਡੀਓ ਬਣ ਰਹੀ ਹੈ:** {p}। ਇਹ ਲਗਭਗ ਇੱਕ ਮਿੰਟ ਵਿੱਚ ਵੀਡੀਓ ਬ੍ਰੀਫਿੰਗ ਵਿੱਚ ਦਿਖੇਗੀ।",
        "video_custom": "**ਤੁਹਾਡੀ ਕਸਟਮ ਵੀਡੀਓ ਬਣ ਰਹੀ ਹੈ:** {p}, {n} ਅਧਿਆਇ, ਹਰ ਨੁਕਤੇ 'ਤੇ ਇੱਕ:",
        "video_custom_how": "ਹਰ ਅਧਿਆਇ ਤੁਹਾਡੇ ਨੁਕਤੇ ਪਿੱਛੇ ਦੇ ਅਸਲ ਅੰਕੜੇ ਦਿਖਾਉਂਦਾ ਹੈ। ਤਿਆਰ ਹੁੰਦੇ ਹੀ ਇਹ ਵੀਡੀਓ ਪਲੇਅਰ ਵਿੱਚ ਖੁੱਲ੍ਹੇਗੀ।",
        "video_ready": "ਨਵੀਆਂ ਵੀਡੀਓ ਪੂਰੇ ਸੰਸਕਰਣ ਵਿੱਚ ਬਣਦੀਆਂ ਹਨ, ਇਸ ਲਈ ਮੈਂ ਤੁਹਾਡੇ ਲਈ ਸਭ ਤੋਂ ਨੇੜੇ ਦੀ ਤਿਆਰ ਬ੍ਰੀਫਿੰਗ ਖੋਲ੍ਹ ਦਿੱਤੀ ਹੈ।",
        "error": "ਮੈਂ ਇਸਦਾ ਜਵਾਬ ਨਹੀਂ ਦੇ ਸਕਿਆ: {ex}",
    },
    "bn": {
        "vs": "বনাম", "rose": "বেড়ে", "fell": "কমে",
        "drivers_title": "**{title} {delta} {verb} {cur} হয়েছে** ({p} বনাম {c})",
        "drivers_head": "| মূল কারণ | পরিবর্তন | % | পরিবর্তনে অংশ", "margin_head": " | মার্জিনে প্রভাব |",
        "drill": "**{name}**-এর বিস্তারিত: ", "which_company": "কোন কোম্পানি থেকে: ", "by_company": "কোম্পানি অনুযায়ী: ",
        "commentary": "**ব্যবস্থাপনার মন্তব্য:** ",
        "no_commentary": "_সংখ্যা দেখায় কী বদলেছে, কিন্তু কেন বদলেছে তা নয়। এই সময়ের জন্য ব্যবস্থাপনার কোনো কারণ এখনও লেখা হয়নি।_",
        "bridge": "**{metric} {a} থেকে বদলে {b} হয়েছে** ({p} বনাম {c})",
        "kpi_head": "| সূচক | এই সময় | আগের সময় | পরিবর্তন |", "kpi_title": "**{co}: {p} বনাম {c}**",
        "ask_why": "কোনো সংখ্যার কারণ জানতে *কেন* জিজ্ঞাসা করুন (যেমন \"খরচ কেন বাড়ল?\")।",
        "anom_title": "**অস্বাভাবিক পরিবর্তন, {p} বনাম {c}**",
        "anom_line": "- **{g}** {pct} ({delta}), যেখানে বছরের এই সময়ে সাধারণত {typ} হয় ({adv})। ব্যবস্থাপনাকে কারণ নিশ্চিত করতে হবে।",
        "adverse": "মুনাফার জন্য খারাপ", "favourable": "মুনাফার জন্য ভালো",
        "anom_none": "- আগের বছরগুলোর একই সময়ের তুলনায় অস্বাভাবিক কিছু নেই।",
        "trend_title": "**{who}: গত {n} {grain}-এ {metric}**", "trend_head": "| সময় | মান |",
        "grain_quarter": "ত্রৈমাসিক", "grain_month": "মাস",
        "rank": "**{p}-এ {metric} {of}টি {grain}-এর মধ্যে {rank} নম্বরে।**", "rank_hl": "- সর্বোচ্চ: {h}; সর্বনিম্ন: {l}।",
        "video": "**আপনার ভিডিও তৈরি হচ্ছে:** {p}। প্রায় এক মিনিটের মধ্যে এটি ভিডিও ব্রিফিং-এ দেখা যাবে।",
        "video_custom": "**আপনার কাস্টম ভিডিও তৈরি হচ্ছে:** {p}, {n}টি অধ্যায়, প্রতিটি পয়েন্টে একটি:",
        "video_custom_how": "প্রতিটি অধ্যায় আপনার পয়েন্টের পেছনের আসল সংখ্যা দেখায়। তৈরি হলেই এটি ভিডিও প্লেয়ারে খুলবে।",
        "video_ready": "নতুন ভিডিও পূর্ণ সংস্করণে তৈরি হয়, তাই আমি আপনার জন্য সবচেয়ে কাছের তৈরি ব্রিফিংটি খুলে দিয়েছি।",
        "error": "আমি এর উত্তর দিতে পারিনি: {ex}",
    },
}
_METRIC_NAMES = {
    "hi": {"Revenue": "राजस्व", "Cost of Sales": "बिक्री की लागत", "Gross Profit": "सकल लाभ", "Gross Margin": "सकल मार्जिन",
           "Operating Expenses": "ऑपरेटिंग खर्च", "Net Profit": "शुद्ध लाभ", "Net Margin": "शुद्ध मार्जिन",
           "Depreciation": "मूल्यह्रास", "All companies": "सभी कंपनियाँ", "Interest": "ब्याज", "Income Tax": "आयकर"},
    "pa": {"Revenue": "ਆਮਦਨ", "Cost of Sales": "ਵਿਕਰੀ ਦੀ ਲਾਗਤ", "Gross Profit": "ਕੁੱਲ ਮੁਨਾਫ਼ਾ", "Gross Margin": "ਕੁੱਲ ਮਾਰਜਿਨ",
           "Operating Expenses": "ਓਪਰੇਟਿੰਗ ਖਰਚ", "Net Profit": "ਸ਼ੁੱਧ ਮੁਨਾਫ਼ਾ", "Net Margin": "ਸ਼ੁੱਧ ਮਾਰਜਿਨ",
           "Depreciation": "ਘਸਾਈ", "All companies": "ਸਾਰੀਆਂ ਕੰਪਨੀਆਂ", "Interest": "ਵਿਆਜ", "Income Tax": "ਆਮਦਨ ਕਰ"},
    "bn": {"Revenue": "আয়", "Cost of Sales": "বিক্রয়ের খরচ", "Gross Profit": "মোট মুনাফা", "Gross Margin": "মোট মার্জিন",
           "Operating Expenses": "অপারেটিং খরচ", "Net Profit": "নিট মুনাফা", "Net Margin": "নিট মার্জিন",
           "Depreciation": "অবচয়", "All companies": "সব কোম্পানি", "Interest": "সুদ", "Income Tax": "আয়কর"},
}


def T(lang: str, key: str, **kw) -> str:
    return _T.get(lang, _T["en"])[key].format(**kw)


def name(lang: str, english: str) -> str:
    """Metric / line names in the chosen language; account and company names stay in English."""
    if lang == "en":
        return english
    names = _METRIC_NAMES[lang]
    if english in names:
        return names[english]
    m = re.match(r"(.+) \((.+)\)$", english)  # "Marketing (Operating Expenses)"
    return f"{m.group(1)} ({names.get(m.group(2), m.group(2))})" if m else english


def system_note(lang: str) -> str:
    """Instruction appended to Claude's system prompt."""
    if lang == "en":
        return "\n- Reply in the language the user writes in (English, Hindi, Punjabi or Bengali)."
    return (f"\n- Reply in {({'hi': 'Hindi', 'pa': 'Punjabi', 'bn': 'Bengali'})[lang]} in its own script. "
            "Keep $ amounts, percentages, period names (Q1 FY2027) and account/company names exactly as the tools return them.")
