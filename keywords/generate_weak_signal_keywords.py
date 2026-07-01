#!/usr/bin/env python3
"""Regenerate the Beiersdorf weak-signal keyword library.

Why this exists
---------------
The previous library (00_master_all_keyword_sets.json, ~6,200 strings) optimized
for brand/category *coverage*. Measured against the Workflow-1 "Weak Signal
Quality Gates" spec, most of it is exactly what the downstream gates DISCARD:

  * Product sentiment  -> "NIVEA greasy", "NIVEA overpriced" (brand pulse)
  * Category baseline  -> "sensitive skin", "skin barrier", "hydration"
  * Competitive watch  -> competitor launches
  * Templated junk      -> "melatonin skincare skincare", ingredient x {"", "skincare",
                           "patent", "clinical trial"} cartesian products

The spec defines a weak signal as evidence of a NEW or CHANGING consumer
behavior, tension, workaround, expectation, usage occasion, or language, and it
tells the system to "reward interpretation, not volume."

This generator therefore produces a curated set of *behavior / novelty probes*
organized by the spec's novelty triggers (new usage occasion, new workaround,
new audience, new tension, new combination, new language, growth-from-low-base)
across every Beiersdorf category space (face/derma/barrier, sun/SPF, body,
deodorant, lip/hand, wound care/adhesive, scalp & new surfaces), plus the
cross-cutting behavior lenses. Brand names appear ONLY when the signal is an
off-label usage behavior (e.g. "aquaphor for tattoo aftercare" -- the spec's own
example), never as brand-pulse sentiment.

Output schema matches the original master file:
  { project, version, design_notes, files, categories, data }
where data[category] = [ {name, sources, keywords[]}, ... ].
"""

from __future__ import annotations

import json
from pathlib import Path

# --- source presets ----------------------------------------------------------
# Consumer sources surface behavior/usage/tension language; retailer reviews add
# usage-occasion and complaint-as-need signal; science/IP sources catch
# ingredient/mechanism momentum from a low base. Our live US pipeline covers the
# starred ones: Google Trends, YouTube, Sephora/Ulta/iHerb reviews.
CONSUMER = [
    "Reddit", "TikTok", "Instagram", "YouTube",
    "Google Search / Autocomplete", "Google Trends",
    "Amazon reviews", "Sephora reviews", "Ulta reviews", "iHerb reviews",
]
RETAIL = ["Amazon reviews", "Sephora reviews", "Ulta reviews", "iHerb reviews", "Target reviews"]
SCIENCE = [
    "PubMed", "ClinicalTrials.gov", "Google Scholar",
    "Google Patents", "Espacenet", "The Lens",
]
TRENDS = ["Google Trends", "Google Search / Autocomplete", "TikTok", "YouTube"]
# Regulatory / safety signals live in press, filings, and search rather than reviews.
NEWS = [
    "news", "beauty trade press", "FDA / regulatory filings", "Reddit",
    "Google Search / Autocomplete", "Google Trends", "TikTok",
]
STARTUP = [
    "PitchBook", "Crunchbase", "CB Insights", "LinkedIn", "startup websites",
    "beauty trade press", "Reddit", "Google Search / Autocomplete", "Google Trends",
]
# Regional diffusion: where trends start before US adoption (excluded from US-only runs).
REGIONAL = [
    "Xiaohongshu", "Douyin", "Naver", "Olive Young", "Hwahae", "@cosme",
    "TikTok", "YouTube", "Google Trends",
]


# --- curated keyword sets -----------------------------------------------------
# Each entry: (category_key, set_name, sources, [keywords])
# Keywords are behavior/novelty probes, NOT brand pulse or bare category truths.
SETS = [
    # 1. Face / derma / barrier behavior probes (Eucerin / derma space)
    ("face_derma_barrier_signals", "barrier_behavior_and_tension", CONSUMER, [
        "moisturizer sandwich retinol", "tretinoin buffering with moisturizer",
        "slugging with tretinoin irritation", "barrier repair after over exfoliating",
        "skin cycling for sensitive skin", "azelaic acid for rosacea flare",
        "azelaic acid instead of prescription", "sensitive skin reacting to actives overload",
        "reactive skin after chemical peel", "fungal acne safe moisturizer",
        "malassezia safe routine", "compromised barrier flaking cure",
        "hypochlorous acid spray for eczema", "ectoin for sensitive skin barrier",
        "beta glucan for redness soothing", "peptide serum instead of retinol",
        "bakuchiol for retinol sensitive skin", "skin barrier reset routine",
        "over moisturized skin barrier", "moisture barrier repair overnight",
        "tret purging vs breakout", "retinoid dermatitis around eyes",
        "eczema on eyelids treatment", "perioral dermatitis fluoride toothpaste",
        "topical steroid withdrawal redness", "cortisol face debunk",
        "skin flooding technique dry skin", "urea 10 percent for rough skin",
        "panthenol for post procedure healing", "centella for laser aftercare",
        "fragrance free but still irritating", "essential oil irritation backlash",
        "everything irritates my face now", "niacinamide purging myth",
        "winter barrier cracking cheeks", "indoor heating dry skin routine",
        "airplane skin barrier hydration", "ozempic face skin laxity",
        "glp-1 skin sagging skincare", "pdrn salmon dna for acne scars",
    ]),

    # 2. Sun / SPF behavior probes
    ("sun_care_spf_signals", "spf_usage_and_tension", CONSUMER, [
        "sunscreen pilling under makeup", "no white cast mineral sunscreen",
        "mineral sunscreen no white cast dark skin", "reapply sunscreen over makeup",
        "sunscreen powder reapplication", "sunscreen stick for reapplication",
        "spf stinging eyes workaround", "chemical sunscreen contact dermatitis",
        "sunscreen for scalp part line", "scalp sunscreen spray thinning hair",
        "sunscreen causing eye irritation", "korean sunscreen vs us regulation",
        "why no good us sunscreen", "buying sunscreen from korea",
        "sunscreen filters not approved in us", "sunscreen under retinol daytime",
        "tinted sunscreen for hyperpigmentation", "sunscreen for melasma prevention",
        "uv patch tracker wearable",
        "sunscreen white cast on deeper skin", "sunscreen that doesn't break me out",
        "non comedogenic spf oily skin", "sunscreen serum hybrid layering",
        "vitamin d deficiency sunscreen fear",
        "sun exposure benefits backlash", "anti sunscreen movement",
        "diy sunscreen danger trend", "zinc paste heavy sunscreen trad trend",
    ]),

    # 3. Body care behavior probes
    ("body_care_signals", "body_usage_and_shift", CONSUMER, [
        "body skincare routine trend", "body serum for crepey skin",
        "retinol body lotion for arms", "body acne bacne treatment routine",
        "keratosis pilaris body scrub", "urea lotion for kp arms",
        "body moisturizer for eczema flare", "ceramide body wash barrier",
        "body lotion slugging legs", "fragrance free body lotion sensitive",
        "body lotion for tattoo maintenance", "lotion for tattoo color longevity",
        "shower routine damaging skin barrier", "hard water skin irritation",
        "shower filter for skin dryness", "body wash stripping skin",
        "body wash ph disrupting barrier", "intimate wash ph safe",
        "vulvar skincare ph safe", "body odor menopause change",
        "body acne after ozempic", "loose skin after weight loss firming",
        "body firming cream glp-1", "stretch mark cream during pregnancy",
        "keratosis pilaris on cheeks kids", "unscented body care fragrance backlash",
        "body retinol purging", "cracked heels occlusive overnight",
        "foot barrier repair socks", "elbow darkness hyperpigmentation body",
        "back acne scars fading body", "collagen body lotion firmness",
        "body skincare for men simple", "menopausal itchy skin body",
        "postpartum body skin changes",
    ]),

    # 4. Deodorant behavior probes
    ("deodorant_signals", "deo_usage_and_shift", CONSUMER, [
        "whole body deodorant trend", "deodorant for private areas safe",
        "deodorant for inner thighs chafing", "deodorant for feet odor",
        "aluminum free deodorant not working", "switched back to antiperspirant",
        "natural deodorant adjustment period", "deodorant causing underarm rash",
        "baking soda deodorant irritation", "deodorant for sensitive underarms after shaving",
        "underarm brightening deodorant", "underarm hyperpigmentation cream",
        "deodorant for hormonal body odor", "menopause body odor change",
        "sweat smell change after covid", "deodorant for hyperhidrosis excessive sweat",
        "deodorant wipes for gym reapply", "white marks deodorant on black clothes",
        "deodorant balm no plastic", "refillable deodorant sustainability",
        "kids deodorant early puberty", "deodorant sensitive skin fragrance free",
        "probiotic deodorant microbiome", "mandelic acid for underarm odor",
        "exfoliating armpit for odor", "cream deodorant application",
        "salt crystal deodorant comeback",
    ]),

    # 5. Lip & hand behavior probes
    ("lip_and_hand_signals", "lip_and_hand_usage", CONSUMER, [
        "lip balm addiction rebound", "lip barrier repair overnight",
        "lip mask overnight slugging", "lip filler skincare aftercare",
        "lip peeling from actives", "retinol around lips irritation",
        "lip sunscreen spf reapply", "dark lips lightening balm",
        "lip balm for perioral dermatitis", "lanolin lip balm allergy",
        "lip balm without fragrance sensitive", "chronic chapped lips cause",
        "angular cheilitis corner mouth cream", "lip plumper irritation tingle",
        "hand cream for eczema cracking", "hand sanitizer damaged skin barrier",
        "cracked knuckles winter repair", "hand cream that absorbs no grease",
        "overnight hand mask gloves", "hand sunscreen for aging spots",
        "age spots on hands treatment", "hand cream for nurses frequent washing",
        "cuticle oil for peeling skin", "dyshidrotic eczema hands treatment",
        "hand psoriasis cream otc", "hand barrier repair occlusive",
    ]),

    # 6. Wound care & adhesive behavior probes (Hansaplast / Elastoplast space)
    ("wound_care_adhesive_signals", "wound_and_adhesive_usage", CONSUMER + SCIENCE[:2], [
        "hydrocolloid patch for cystic acne", "pimple patch for period breakouts",
        "hydrocolloid for weeping eczema", "hydrocolloid bandage for blisters overnight",
        "microneedle acne patch trend", "bandage adhesive allergy alternative",
        "adhesive free wound dressing sensitive", "silicone scar sheet surgery aftercare",
        "silicone gel for keloid scar", "scar patch for c section",
        "scar tape for tattoo cover healing", "waterproof bandage for swimming kids",
        "bandage that stays on sweat", "blister prevention patch running",
        "heel blister hydrocolloid hack", "acne patch overnight results",
        "occlusive for wound healing scar", "hypertrophic scar treatment otc",
        "burn scar cream at home", "bandage for kids eczema scratching",
        "liquid bandage for cracked skin", "hydrocolloid for ingrown hair",
        "patch for bug bite itch relief", "adhesive remover gentle skin",
        "medical tape sensitive skin reaction", "wound care for diabetic foot home",
        "scar massage after surgery routine", "silicone patch for stretch marks",
    ]),

    # 7. Scalp & "skinification" of new surfaces
    ("scalp_and_new_surface_signals", "skinification_new_surfaces", CONSUMER, [
        "scalp skincare routine", "scalp barrier repair serum",
        "scalp exfoliation for buildup", "scalp sunscreen for part",
        "bald head skincare routine", "scalp niacinamide serum",
        "scalp acne treatment salicylic", "scalp eczema seborrheic routine",
        "scalp dryness flaking not dandruff", "scalp microbiome balance",
        "scalp health for hair growth", "hairline sunscreen protection",
        "scalp retinol for hair", "skinification of hair care",
        "scalp serum peptides", "scalp psoriasis otc routine",
        "ear skincare acne behind ears", "neck skincare tech neck lines",
        "neck sunscreen aging", "chest skincare decollete wrinkles",
        "chest sun damage repair", "under eye barrier repair",
        "eyelid eczema skincare safe", "nipple cream breastfeeding",
        "feet skincare routine barrier", "scalp slugging oil overnight",
        "scalp spf spray non greasy",
    ]),

    # 8. Ingredient / format shift signals (emerging ingredient BEHAVIOR & formats)
    ("ingredient_and_format_shift_signals", "ingredient_and_format_momentum", CONSUMER + SCIENCE, [
        "retinol alternative for sensitive skin", "bakuchiol vs retinol results",
        "peptides instead of retinol", "pdrn salmon dna serum hype",
        "exosome skincare at home", "growth factor serum worth it",
        "ectoin for barrier repair", "beta glucan vs hyaluronic acid",
        "polyglutamic acid instead of hyaluronic", "tranexamic acid for melasma otc",
        "thiamidol for dark spots", "azelaic acid over the counter high percent",
        "mandelic acid for sensitive acne", "pha for sensitive exfoliation",
        "hypochlorous acid spray trend", "fermented ingredient skincare",
        "postbiotic skincare barrier", "prebiotic moisturizer microbiome",
        "copper peptide with vitamin c conflict", "encapsulated retinol less irritation",
        "slow release retinol format", "stick format skincare on the go",
        "powder sunscreen reapplication format", "cushion sunscreen format",
        "waterless skincare concentrate", "refillable serum sustainability",
        "microbiome friendly preservative free", "melatonin night skincare",
        "snail mucin sensitive skin reaction", "beef tallow skincare trend",
        "tallow balm for eczema", "castor oil for skin barrier trend",
        "rice water skincare diy", "sea moss skincare hype",
    ]),

    # 9. Life-stage / new-audience signals
    ("life_stage_and_new_audience_signals", "new_audience_and_life_stage", CONSUMER, [
        "perimenopause skin barrier changes", "menopause skincare estrogen decline",
        "menopausal dryness itchy skin", "adult acne perimenopause",
        "teen skincare over exfoliation damage", "preteen sephora skincare backlash",
        "kids using anti aging products concern", "12 year old retinol harm",
        "men skincare simple routine beginner", "men anti aging entry",
        "skincare for darker skin tones hyperpigmentation", "sunscreen for deep skin no ash",
        "pregnancy safe skincare swaps", "pregnancy acne safe actives",
        "postpartum melasma treatment", "breastfeeding safe skincare",
        "skincare after 60 mature thinning", "elderly skin fragility tears",
        "senior skin barrier care caregiver", "chemo treatment skin dryness sensitive",
        "trans hormone therapy skin changes", "testosterone acne skincare",
        "athletes sweat acne skincare", "night shift worker skin barrier",
        "travel skincare barrier long haul", "eczema toddlers prevention barrier",
        "baby skin barrier eczema prevention", "diaper rash cream adult incontinence",
        "busy parents one step skincare",
    ]),

    # 10. Usage occasion / workaround / substitution (off-label behavior -- core weak signals)
    ("usage_occasion_and_workaround_signals", "off_label_and_workarounds", CONSUMER + RETAIL, [
        "aquaphor for tattoo aftercare", "healing ointment baby chapped cheeks",
        "occlusive lip mask overnight", "healing ointment cracked heels overnight",
        "vaseline instead of aquaphor lanolin", "lanolin free occlusive alternative",
        "zinc paste occlusive barrier", "diaper cream for adult chafing",
        "zinc oxide for adult butt acne", "diaper rash cream for face redness",
        "nipple cream for lips", "hemorrhoid cream for under eye bags",
        "hydrocolloid for cold sore", "sunscreen as makeup primer",
        "moisturizer as slugging occlusive", "petroleum jelly wound healing debate",
        "unscented lotion for tattoo healing", "sunscreen stick over makeup reapply",
        "occlusive over retinol to reduce irritation", "moisturizer sandwich exfoliant",
        "spot treating hydrocolloid before event", "layering sunscreen over serum pilling fix",
        "ice water face dunk trend", "slugging body legs winter",
        "overnight glove hand mask hack", "sock occlusive cracked heels",
        "gua sha for barrier redness", "face taping wrinkles overnight",
    ]),

    # 11. Tension / avoidance / unmet-need language
    ("tension_avoidance_and_unmet_need_signals", "unmet_need_and_rejection", CONSUMER, [
        "everything irritates my sensitive skin", "nothing fixes my skin barrier",
        "sensitive skin can't tolerate actives", "fragrance in skincare backlash",
        "clean beauty essential oil irritation", "over exfoliation regret recovery",
        "actives overload damaged skin", "too many steps skincare fatigue",
        "skincare routine burnout simplifying", "skinimalism fewer products",
        "wish sunscreen didn't sting eyes", "wish there was fragrance free version",
        "why is there no us korean sunscreen", "why does mineral sunscreen leave white cast",
        "deodorant stains ruining clothes frustration", "lip balm makes lips worse",
        "moisturizer not moisturizing enough", "body lotion feels greasy sticky",
        "sunscreen breaks me out every time", "reformulation ruined my holy grail",
        "discontinued product looking for dupe", "affordable dupe for expensive derma cream",
        "prescription tretinoin alternative otc", "can't afford dermatologist skincare",
        "insurance won't cover eczema cream", "maskne breakouts lingering",
        "pollution skin damage city", "hard water ruining skin",
        "menopause skin nobody talks about", "no products for mature acne",
        "gap in market sensitive acne prone",
    ]),

    # 12. Emerging language / weak-signal vocabulary (NewLanguage trigger for Trends/social)
    # NOTE: bare generic labels ("microbiome", "anti-aging", "wellness") are
    # explicitly non-qualifying per the Opportunity Radar spec. Entries here are
    # specific emerging *phrases* (NewLanguage trigger), not broad themes.
    ("emerging_language_and_weak_signal_phrases", "emerging_vocabulary", TRENDS, [
        "skin cycling", "skin flooding", "moisture sandwich",
        "skin barrier era", "cortisol face", "ozempic face", "glp-1 face",
        "inflammaging", "skinification", "morning shed routine",
        "underconsumption core skincare", "no white cast",
        "reactive skin", "acne mapping face",
        "seed oil face debate", "sunscreen contrarian", "beef tallow skincare",
        "glazed donut skin", "lymphatic drainage face",
        "gua sha barrier", "exposome skincare", "skin barrier maxxing",
    ]),

    # --- expansion sets (same categories, deeper coverage of the richest lanes) ---
    ("face_derma_barrier_signals", "barrier_behavior_expansion", CONSUMER, [
        "double cleansing damaging barrier", "moisture barrier stinging serum",
        "how to repair barrier without buying products", "minimalist routine to heal barrier",
        "azelaic acid purging timeline", "tranexamic acid for redness rosacea",
        "skin barrier test at home", "steroid cream withdrawal face flare",
    ]),
    ("sun_care_spf_signals", "spf_usage_expansion", CONSUMER, [
        "hybrid mineral chemical sunscreen", "reapplying spf with kids outdoors",
    ]),
    ("body_care_signals", "body_usage_expansion", CONSUMER, [
        "body exfoliant overuse irritation", "slugging arms for kp",
        "body wash for eczema fragrance free", "menopause skin thinning body cream",
        "sweat acne on back gym", "tallow for body eczema",
    ]),
    ("deodorant_signals", "deo_usage_expansion", CONSUMER, [
        "deodorant reaction after laser hair removal", "underarm detox mask trend",
        "solid vs cream deodorant sensitive",
    ]),
    ("lip_and_hand_signals", "lip_and_hand_expansion", CONSUMER, [
        "lip barrier damage from lip liner", "lip sunscreen without white cast",
        "hand cream for hairdressers dermatitis", "hand eczema flare winter gloves",
        "cuticle barrier repair", "hangnail prevention hand care",
        "hand cream that isn't greasy for typing", "lip slugging with vaseline",
    ]),
    ("wound_care_adhesive_signals", "wound_and_adhesive_expansion", CONSUMER, [
        "hydrocolloid for popped pimple healing", "scar cream for surgery incision line",
        "waterproof bandage for eczema wet wrap", "bandage for sensitive elderly skin tears",
        "pimple patch under makeup daytime", "hydrocolloid for eyebrow wax burn",
    ]),
    ("scalp_and_new_surface_signals", "skinification_expansion", CONSUMER, [
        "scalp barrier damage over washing", "scalp sunscreen for men balding",
        "scalp toner exfoliating buildup", "post color scalp irritation soothe",
        "scalp psoriasis vs dandruff difference", "scalp care for wig glue irritation",
    ]),
    ("ingredient_and_format_shift_signals", "ingredient_format_expansion", CONSUMER + SCIENCE, [
        "tretinal vs retinol sensitive", "azelaic acid formulation grittiness",
        "cushion spf reapplication compact", "serum stick barrier on the go",
        "amino acid cleanser for barrier", "spray moisturizer for body ease",
        "biofermented lactobacillus skincare", "cica pdrn combination product",
    ]),
    ("life_stage_and_new_audience_signals", "new_audience_expansion", CONSUMER, [
        "andropause men skin changes", "insulin resistance acne adult",
        "menopause rosacea flare", "hot flash flushing skincare",
        "c section scar new mom skincare", "wheelchair user pressure skin care",
        "eczema in babies of color", "kids sensory friendly sunscreen texture",
    ]),
    ("usage_occasion_and_workaround_signals", "off_label_expansion", CONSUMER + RETAIL, [
        "healing ointment pierced ears", "healing ointment dry nose cold",
        "zinc paste wind burn cheeks", "vaseline for slugging drugstore",
        "diaper cream for period chafing", "hydrocolloid for blister new shoes",
        "body lotion for face dry patch hack", "lip balm for cuticles on the go",
        "moisturizer to oil cleanse remove makeup",
        "spot hydrocolloid over active pimple overnight",
    ]),
    ("tension_avoidance_and_unmet_need_signals", "unmet_need_expansion", CONSUMER, [
        "tired of 10 step routine", "skincare too expensive inflation cutting back",
        "cheaper alternative to prescription retinoid", "sensitive skin nothing works despair",
        "product reformulated worse texture", "why do all sunscreens sting",
        "fragrance free still says parfum confusion", "greasy sunscreen ruins makeup",
    ]),
    ("emerging_language_and_weak_signal_phrases", "emerging_vocabulary_expansion", TRENDS, [
        "barrier repair era", "skin fasting", "microbiome reset skincare",
        "protein moisturizing skin", "collagen banking",
        "preventative botox skincare backlash", "sunscreen truther",
        "skin flooding for oily skin", "dermfluencer backlash",
        "skin barrier maxxing routine", "slug life skincare",
        "sleepmaxxing skincare", "cycle syncing skincare",
        "retinol sandwich method", "skin barrier diet",
        "no makeup skin trend", "glass skin barrier method",
        "skin barrier diet protein", "derm grade drugstore",
        "celebrity skincare launch fatigue", "clinical minimalism skincare",
        "filter free skin movement", "skin barrier girl era",
    ]),

    # 13. Adjacent / cross-domain origination -- signals that start OUTSIDE beauty
    # (weight management, longevity, hormonal health, fitness, aesthetic medicine)
    # but carry plausible skin-health / claims / portfolio implications for Beiersdorf.
    ("adjacent_and_cross_domain_signals", "weight_management_and_metabolic", CONSUMER, [
        "loose skin after rapid weight loss", "ozempic body skin firming",
        "glp-1 skin elasticity loss", "skin sagging semaglutide",
        "body recomposition loose skin care", "glp-1 hair thinning scalp care",
        "metabolic health skin glow", "blood sugar skin aging glycation",
        "muscle gain stretch marks skin",
    ]),
    ("adjacent_and_cross_domain_signals", "longevity_and_biohacking", CONSUMER + SCIENCE, [
        "longevity skincare routine", "senolytics for skin aging",
        "nad skin cream", "biological age skin test",
        "epigenetic skincare", "autophagy skin fasting",
        "mitochondria skin energy serum", "spermidine skincare",
        "urolithin a skin", "peptide bioregulators skin",
        "rapamycin skin cream", "red light therapy at home skin",
    ]),
    ("adjacent_and_cross_domain_signals", "hormonal_and_health_crossover", CONSUMER, [
        "cortisol and skin aging", "thyroid skin dryness",
        "pcos acne skincare routine", "birth control acne rebound",
        "hrt skin improvement", "gut skin axis eczema",
        "leaky gut acne connection", "histamine intolerance skin flushing",
        "seed oil inflammation skin", "carnivore diet skin results",
        "collagen powder skin results", "perimenopause collagen loss skin",
    ]),
    ("adjacent_and_cross_domain_signals", "fitness_and_wellness_context", CONSUMER, [
        "gym acne back sweat", "chlorine skin dryness swimmers",
        "sweat trapped acne workout", "pre workout skincare routine",
        "mouth taping skin overnight", "cold shower skin barrier",
        "infrared sauna collagen skin", "hot yoga skin breakouts", "cold plunge skin benefits",
    ]),
    ("adjacent_and_cross_domain_signals", "aesthetic_medicine_crossover", CONSUMER, [
        "at home microneedling aftercare", "polynucleotide skin booster aftercare",
        "exosome facial at home", "skin booster injectable recovery cream",
        "led mask worth it skin", "microcurrent device skin routine",
        "at home laser skin caution", "prp facial aftercare skincare",
        "filler skin aftercare hydration", "tret microneedling combo caution",
    ]),

    # 14. Review product-search seeds (channel=reviews). SHORT, product-findable
    # terms (ingredient / format / concern, 1-4 words) that actually resolve to
    # SKUs on Sephora/Ulta/iHerb/Amazon search. The weak signal is mined FROM the
    # review text of these products, not from the search term itself.
    ("review_product_search_terms", "face_derma_review_seeds", RETAIL, [
        "ceramide moisturizer", "barrier repair cream", "cica cream",
        "centella serum", "azelaic acid serum", "azelaic acid 10",
        "niacinamide serum", "panthenol cream", "madecassoside cream",
        "beta glucan serum", "ectoin cream", "peptide serum",
        "copper peptide serum", "bakuchiol serum", "retinal serum",
        "encapsulated retinol", "pdrn serum", "hypochlorous acid spray",
        "fragrance free moisturizer", "urea cream 10 percent",
        "tranexamic acid serum", "thiamidol dark spot", "polyglutamic acid serum",
        "mandelic acid serum", "pha toner", "snail mucin essence",
        "postbiotic moisturizer", "amino acid cleanser",
    ]),
    ("review_product_search_terms", "sun_body_review_seeds", RETAIL, [
        "mineral sunscreen", "tinted mineral sunscreen", "sunscreen stick",
        "sunscreen powder spf", "reef safe sunscreen", "sunscreen sensitive skin",
        "baby mineral sunscreen", "scalp sunscreen spray", "korean sunscreen",
        "urea body lotion", "keratosis pilaris lotion", "ceramide body wash",
        "retinol body lotion", "body barrier cream", "stretch mark cream",
        "firming body lotion", "ph balanced body wash", "fragrance free body lotion",
    ]),
    ("review_product_search_terms", "deo_lip_hand_review_seeds", RETAIL, [
        "aluminum free deodorant", "whole body deodorant", "sensitive skin deodorant",
        "clinical strength antiperspirant", "underarm brightening cream",
        "cream deodorant", "refillable deodorant", "lip barrier balm",
        "overnight lip mask", "lanolin free lip balm", "spf lip balm",
        "hand cream eczema", "cuticle oil", "hand barrier cream",
    ]),
    ("review_product_search_terms", "wound_scalp_review_seeds", RETAIL, [
        "hydrocolloid patch", "pimple patch", "microneedle acne patch",
        "silicone scar sheet", "silicone scar gel", "waterproof bandage",
        "sensitive skin bandage", "blister patch", "liquid bandage",
        "healing ointment", "scalp serum", "scalp exfoliant",
        "scalp acne treatment", "seborrheic dermatitis shampoo",
        "led face mask", "red light therapy mask",
    ]),

    # ==== Tier 1 gap fills =====================================================
    # Sun care depth: self-tan, after-sun, and the tanning-revival / sunscreen-
    # skepticism cluster (a hot current signal with sun-care + regulatory impact).
    ("sun_care_spf_signals", "sun_tanning_and_aftercare", CONSUMER, [
        "self tanner without orange", "gradual self tan sensitive skin",
        "tanning nasal spray danger", "melanotan nasal spray trend",
        "injectable tan melanotan", "sunbed revival gen z",
        "tanning oil comeback", "sunscreen skepticism online",
        "sunscreen causes cancer myth", "skipping sunscreen for vitamin d",
        "after sun barrier repair", "sunburn peeling recovery cream",
        "sunburn blister aftercare", "tan extender moisturizer",
        "fake tan patchy fix", "self tan removal exfoliation",
        "tanning drops face gradual", "beta carotene tanning supplement",
        "sun damage reversal actives", "sunspots after tanning treatment",
    ]),
    # Oily / acne-prone / pore / sebum axis (library was dry/barrier-biased).
    ("face_derma_barrier_signals", "oily_acne_pore_signals", CONSUMER, [
        "sebum control serum oily skin", "large pores minimizing routine",
        "sebaceous filaments nose confusion", "blackheads vs sebaceous filaments",
        "closed comedones forehead treatment", "fungal acne vs closed comedones",
        "mattifying moisturizer oily skin", "oily skin still dehydrated",
        "niacinamide for oil control", "azelaic acid for oily acne",
        "salicylic acid purging oily", "bha for clogged pores",
        "retinoid for large pores", "oil cleansing for acne debate",
        "zinc for sebum control", "pore vacuum damage skin",
        "sebum plugs squeezing harm", "combination skin oily t zone barrier",
        "sunscreen for oily acne prone no breakout", "makeup separating oily skin skincare fix",
    ]),
    # Pharma -> skincare crossover (isotretinoin/Accutane aftercare, spiro, Rx->OTC).
    ("adjacent_and_cross_domain_signals", "pharma_prescription_crossover", CONSUMER + SCIENCE[:2], [
        "accutane dry lips barrier", "isotretinoin lip care routine",
        "accutane skincare routine gentle", "isotretinoin dryness whole body",
        "post accutane barrier repair", "spironolactone hormonal acne skin",
        "spironolactone skin dryness", "tretinoin prescription vs otc retinal",
        "compounded tretinoin online telehealth", "topical minoxidil skin irritation",
        "finasteride skin side effects", "low dose naltrexone skin",
        "metformin skin aging longevity", "hydroquinone banned alternative",
        "prescription retinoid purging support", "azelaic acid prescription strength otc",
        "tirzepatide loose skin", "glp-1 rebound weight skin",
    ]),
    # Regulatory / safety signals (benzene recalls, PFAS, filter approval gaps, MoCRA).
    ("regulatory_and_safety_signals", "safety_and_regulatory", NEWS, [
        "benzene in sunscreen recall", "benzene in dry shampoo recall",
        "benzene in acne products recall", "pfas forever chemicals cosmetics",
        "pfas in sunscreen concern", "mocra cosmetic regulation impact",
        "us sunscreen filters outdated fda", "eu approved sunscreen filters us ban",
        "bemotrizinol approved us", "formaldehyde releasers in skincare",
        "parabens safety reassessment", "titanium dioxide sunscreen safety",
        "nanoparticle zinc oxide safety", "retinol eu concentration limit",
        "endocrine disruptor chemical sunscreen", "phenoxyethanol safety baby",
        "fragrance allergen labeling eu", "lead contamination cosmetics",
        "microplastics exfoliant ban", "talc asbestos lawsuit cosmetics",
        "clean beauty greenwashing backlash",
    ]),
    # Tech / AI / diagnostics / personalization (the PRD's own example space).
    ("technology_and_personalization_signals", "tech_ai_diagnostics", CONSUMER, [
        "ai skin analysis app accuracy", "at home skin scanner device",
        "ai skincare routine builder", "personalized serum subscription",
        "skin microbiome test kit at home", "dna based skincare personalization",
        "ai dermatologist app diagnosis", "smart mirror skin tracking",
        "wearable uv sensor patch", "skin hydration sensor device",
        "led mask fda cleared wrinkles", "microcurrent device long term results",
        "at home rf microneedling device", "ai skin coaching sensitive skin",
        "yuka app skincare scores", "ingredient checker app skincare",
        "skincare fridge worth it", "3d printed personalized mask",
        "app tracks skin hormone cycle", "teledermatology routine plan",
    ]),

    # ==== Tier 2 gap fills =====================================================
    # Men's grooming (NIVEA Men space).
    ("mens_grooming_signals", "mens_skin_and_grooming", CONSUMER, [
        "men skincare routine minimal beginner", "beard dandruff seborrheic dermatitis",
        "beard itch barrier under beard", "razor bumps pseudofolliculitis treatment",
        "razor burn neck sensitive men", "ingrown hairs beard men",
        "aftershave alcohol free barrier", "men sunscreen no white cast daily",
        "men retinol starter anti aging", "men eye cream dark circles",
        "men body acne back gym", "men sensitive skin fragrance free",
        "mens moisturizer with spf", "men hyperpigmentation dark spots",
        "teen boys acne routine simple", "men lip balm chronic chapped",
        "men deodorant irritation sensitive", "scalp sunscreen balding men",
    ]),
    # Luxury / prestige (La Prairie, Chantecaille) -- incl. down-trading tension.
    ("luxury_prestige_signals", "prestige_and_downtrading", CONSUMER, [
        "luxury longevity skincare worth it", "prestige barrier cream dupe",
        "caviar skincare science hype", "exosome luxury serum price",
        "expensive cream vs drugstore barrier", "luxury skincare downgrade recession",
        "quiet luxury skincare minimal", "prestige sunscreen elegant texture",
        "growth factor luxury serum", "luxury skincare menopause targeted",
        "high end skincare clinical proof demand", "prestige moisturizer fragrance irritation",
        "splurge vs save skincare barrier", "stem cell luxury skincare",
        "gold skincare gimmick backlash", "prestige regimen simplify fewer steps",
        "diamond peptide luxury cream", "luxury skincare longevity claim",
    ]),
    # Underserved / less-covered conditions.
    ("underserved_conditions_signals", "underserved_skin_conditions", CONSUMER, [
        "hidradenitis suppurativa skincare routine", "hidradenitis antibacterial wash",
        "vitiligo skincare sun protection", "vitiligo camouflage cream",
        "milia around eyes treatment", "milia from heavy cream",
        "folliculitis body wash treatment", "scalp folliculitis breakout",
        "post inflammatory hyperpigmentation acne", "pih dark marks fading routine",
        "post inflammatory erythema redness", "keratosis pilaris face cheeks",
        "sebaceous hyperplasia bumps treatment", "steroid induced rosacea recovery",
        "dyshidrotic eczema hands stress", "psoriasis body barrier moisturizer",
        "chronic hives skin barrier", "notalgia paresthetica back itch",
        "lichen planus skincare", "granuloma annulare skin",
    ]),
    # Claims-as-signal: emerging / contested marketing claims.
    ("claims_language_signals", "emerging_and_contested_claims", CONSUMER, [
        "clinically proven skincare skepticism", "dermatologist tested meaningless claim",
        "hypoallergenic claim not regulated", "fragrance free vs unscented confusion",
        "microbiome friendly claim skincare", "non toxic skincare claim misleading",
        "reef safe sunscreen claim unregulated", "cortisol lowering skincare claim",
        "menopause skincare marketing claim", "longevity skincare claim proof",
        "barrier friendly claim overused", "cosmeceutical vs drug claim line",
        "epigenetic skincare claim hype", "stem cell claim skincare misleading",
        "collagen topical absorption myth claim", "spf in makeup claim insufficient",
        "waterproof sunscreen claim banned", "natural skincare greenwashing claim",
        "patented ingredient marketing claim", "clean beauty claim backlash",
    ]),

    # ==== Structural: science/IP channel =======================================
    ("science_and_ip_signals", "mechanism_ingredient_ip", SCIENCE, [
        "skin senescence senolytics research", "topical glp-1 skin study",
        "sirtuin activator skin aging", "skin microbiome transplant study",
        "malassezia targeted therapy patent", "aryl hydrocarbon receptor skin",
        "cannabinoid receptor skin inflammation", "peptide bioregulator clinical skin",
        "exosome topical delivery patent", "polynucleotide pdrn wound healing study",
        "ectoin barrier clinical trial", "postbiotic lysate skin barrier study",
        "melanocyte stem cell pigmentation", "autophagy skin aging mechanism",
        "klotho skin longevity", "nad precursor topical skin",
        "skin glycation age patent", "microneedle patch drug delivery skin",
        "antimicrobial peptide acne research", "circadian skin repair melatonin study",
        "epidermal barrier lipid synthesis research", "senotherapeutic cosmetic patent",
        "new photoprotection filter patent", "blue light skin damage study",
        "cutibacterium acnes microbiome study", "gut skin axis clinical evidence",
        "adhesive wound dressing silicone patent", "hydrogel wound patch patent",
        "transdermal peptide delivery patent", "encapsulated retinoid stability patent",
        "new uv filter bemotrizinol study", "broad spectrum uva1 filter research",
        "skin lipid barrier ceramide synthesis", "filaggrin mutation eczema research",
        "topical microbiome modulation study", "live biotherapeutic skincare clinical",
        "RNA interference skin aging", "CRISPR skin gene therapy research",
        "biomarker skin aging epigenetic clock", "wearable skin hydration sensor study",
        "hypochlorous acid antimicrobial skin trial", "ectoin stress protection skin study",
        "postbiotic lysate atopic dermatitis trial", "oral collagen skin elasticity meta analysis",
    ]),

    # ==== Structural: regional / diffusion lane (exclude in US-only runs) =======
    ("regional_diffusion_signals", "cross_market_diffusion", REGIONAL, [
        "korean sunscreen filters diffusion us", "k beauty barrier trend us adoption",
        "japanese sunscreen milk texture", "j beauty minimalist skincare",
        "chinese cica repair trend", "c beauty snail exosome",
        "korean skin cycling method origin", "japanese double cleansing revival",
        "olive young viral barrier product", "hwahae rated sensitive skincare korea",
        "xiaohongshu skincare hack trend", "korean pdrn salmon dna trend",
        "korean sunscreen reapplication culture", "japanese uv wearable protection",
        "korean microbiome skincare", "thai sunscreen humidity resistant",
        "indian ayurvedic barrier skincare", "brazilian body care ritual",
        "korean pimple patch origin", "korean scalp skincare trend",
        "japanese overnight lip care", "korean glass skin barrier method",
        "korean sunscreen us import delay", "india sunscreen gel trend",
        "brazil body sunscreen humidity", "middle east halal skincare barrier",
        "indian ubtan barrier revival", "mexican pharmacy sunscreen import",
        "tiktok k beauty us adoption lag", "sephora korean brand expansion us",
    ]),

    # ==== v3: competitive/launch + portfolio whitespace ========================
    # Competitive watch WITHOUT brand-pulse noise: launches, indie momentum,
    # category shifts — routed to Competitive Watch, not weak signal, unless
    # consumer behavior change is visible.
    ("competitive_launch_and_startup_signals", "launch_and_indie_momentum", STARTUP + CONSUMER[:6], [
        "indie skincare brand sephora launch", "derm brand clinical launch backlash",
        "skincare startup barrier repair funding", "beauty biotech startup skin microbiome",
        "new sunscreen filter brand launch us", "celebrity skincare launch science backed",
        "tiktok shop skincare viral launch", "dupe brand overtaking prestige sales",
        "pharmacy brand entering prestige skincare", "mass brand clinical derm line launch",
        "refillable skincare startup subscription", "waterless beauty startup format",
        "men's skincare brand launch drugstore", "longevity skincare startup funding",
        "acne patch brand category expansion", "body care brand face expansion launch",
        "korean brand us retail launch", "indie deodorant whole body launch",
        "luxury brand downmarket line launch", "clinical brand tiktok virality",
        "startup exosome serum launch", "dermocosmetic brand pharmacy expansion",
        "new adhesive wound care startup", "silicone scar brand direct consumer",
        "spf brand class action lawsuit", "brand reformulation consumer backlash launch",
        "discontinued cult product replacement hunt", "white label derm brand explosion",
        "creator founded skincare launch", "science influencer brand launch",
        "peptide brand clinical claim launch",
    ]),
    # Portfolio whitespace: need-states mapped to Beiersdorf spaces without brand pulse.
    ("portfolio_whitespace_signals", "beiersdorf_category_need_states", CONSUMER, [
        "sport deodorant thigh chafing", "outdoor worker spf reapply sweat",
        "sun stick reapply hiking sports", "after sun cooling gel sunburn",
        "lip balm addiction rebound peeling", "labello alternative lanolin free",
        "men face wash post gym simple", "men aftershave burn barrier repair",
        "callus cream cracked heel worker", "blister patch marathon running",
        "waterproof bandage swimming pool kids", "sensitive skin bandage removal pain",
        "nurse hand cream frequent washing", "construction worker sunscreen daily",
        "baby eczema prevention first months", "toddler sunscreen sensory texture",
        "mass market clinical derm crossover", "drugstore barrier cream upgrade demand",
        "refill pouch body lotion sustainability", "travel size spf compliance habit",
        "elderly skin tear prevention cream", "caregiver wound care at home",
        "sunscreen school reapply child", "period acne chin patch routine",
    ]),

    # Review seeds: concern-led findable queries (weak signal mined from review text).
    ("review_product_search_terms", "concern_led_review_seeds", RETAIL, [
        "fragrance free eye cream", "barrier repair lip balm",
        "non comedogenic mineral sunscreen", "sensitive skin body wash",
        "sport sunscreen sweat resistant", "after sun aloe gel",
        "blister patch running shoes", "healing ointment eczema",
        "whole body deodorant sensitive", "men face moisturizer spf",
        "baby mineral sunscreen eczema", "scar gel silicone sheet",
        "fungal acne moisturizer", "rosacea friendly sunscreen",
        "pregnancy safe retinol alternative", "dark spot corrector tranexamic",
        "retinol eye cream sensitive", "aha exfoliant sensitive skin",
        "bha salicylic cleanser", "benzoyl peroxide spot treatment",
        "sulfur acne mask", "clay mask oily skin", "cica sheet mask",
        "pore minimizing niacinamide serum", "mattifying spf moisturizer",
        "gradual self tan face", "tanning drops face", "sunburn relief gel",
        "aftershave balm sensitive", "cradle cap baby cream",
        "colloidal oatmeal eczema cream", "micellar water sensitive skin",
        "medicated lip balm cold sore", "azelaic acid cream rosacea",
    ]),

    # 25. Ingestible / nutricosmetic (inside-out) behavior probes. Highly relevant
    # to the iHerb review lane and the "beauty from within" crossover.
    ("ingestible_and_nutricosmetic_signals", "inside_out_beauty_probes", CONSUMER, [
        "ingestible sunscreen pills safety", "oral sunscreen supplement fern",
        "polypodium leucotomos sun protection", "astaxanthin skin uv protection",
        "marine collagen skin results", "vegan collagen booster skin",
        "collagen peptides wrinkles study", "ceramide supplement skin barrier",
        "hyaluronic acid supplement skin", "probiotic supplement for eczema",
        "omega 3 for skin barrier", "nad supplement skin aging",
        "gut health supplement acne", "zinc supplement hormonal acne",
        "vitamin d skin barrier deficiency", "silica supplement skin elasticity",
        "beauty gummies effectiveness", "inside out beauty supplements",
        "spermidine supplement skin longevity", "urolithin a skin supplement",
    ]),

    # 26. Intimate & menopausal-intimate skincare (adjacent, fast-growing).
    ("intimate_and_menopausal_intimate_signals", "intimate_care_probes", CONSUMER, [
        "menopause vaginal dryness cream otc", "vulva skincare routine ph",
        "intimate area hyperpigmentation cream", "intimate skincare fragrance free",
        "perimenopause intimate dryness", "bikini line ingrown hair treatment",
        "intimate area barrier cream chafing", "ph balanced intimate wash sensitive",
        "menopause skin thinning intimate", "postpartum intimate skincare healing",
        "intimate deodorant safety concern", "vulvar eczema soothing cream",
        "intimate area exfoliation safe", "estrogen cream skin intimate",
    ]),

    # 27. Climate / environment-event skin (rising foresight signal).
    ("climate_and_environment_skin_signals", "climate_skin_probes", CONSUMER, [
        "wildfire smoke skin barrier damage", "air pollution skin aging routine",
        "extreme heat skin breakouts", "humidity skin barrier sweat",
        "ozone pollution skin damage", "climate change skin sensitivity",
        "urban pollution antioxidant serum", "wildfire ash skin cleanse",
        "heat wave prickly heat rash", "cold snap barrier cracking",
        "dry climate dehydrated skin routine", "smog skin dullness routine",
        "microplastics skin absorption concern", "hard water skin barrier filter",
    ]),

    # 28. Neurocosmetics / skin-brain axis (emerging science + discourse).
    ("neurocosmetic_and_skin_brain_signals", "skin_brain_probes", CONSUMER, [
        "stress rash cortisol skincare", "neurocosmetics skin nerve calming",
        "skin brain axis inflammation", "cortisol lowering skincare routine",
        "anxiety skin flare barrier", "adaptogen skincare stress",
        "sensory skincare calming ritual", "vagus nerve skincare massage",
        "psychodermatology stress acne", "sleep stress skin repair",
        "touch therapy skin cortisol", "menthol tingle neuro skincare",
    ]),

    # 29. Digital / blue-light aging (contested but live weak signal).
    ("digital_and_bluelight_aging_signals", "bluelight_aging_probes", TRENDS, [
        "blue light skin aging", "screen light skin damage",
        "blue light spf protection", "digital aging skincare",
        "computer screen skin dullness", "phone light melasma",
        "blue light antioxidant serum", "hev light skin protection",
        "screen time skin breakouts", "indoor light skin aging myth",
    ]),

    # Review seeds for the new nutricosmetic + intimate lanes (product-findable).
    ("review_product_search_terms", "nutricosmetic_intimate_review_seeds", RETAIL, [
        "marine collagen powder", "collagen peptides powder", "astaxanthin supplement",
        "hyaluronic acid supplement", "ceramide skin supplement", "skin probiotic supplement",
        "oral sunscreen supplement", "beauty collagen gummies", "silica skin supplement",
        "omega 3 skin supplement",
        "intimate wash ph balanced", "vulva cream sensitive",
        "intimate moisturizer menopause", "ingrown hair serum bikini",
        "intimate area brightening cream",
    ]),
]


# Channel routing by category.
#   reviews          -> product-findable search seeds for retail review scraping.
#   science          -> mechanism/ingredient/IP terms for PubMed/patents.
#   regional_diffusion -> where a trend starts before US adoption (exclude in US-only runs).
#   social_trends    -> everything else: discourse/search discovery (Trends/YouTube/social).
# Review scrapers return nothing for long behavioral phrases, so retail-review
# sources are stripped from social_trends sets to avoid wasted discovery spend.
REVIEW_CATEGORIES = {"review_product_search_terms"}
SCIENCE_CATEGORIES = {"science_and_ip_signals"}
REGIONAL_CATEGORIES = {"regional_diffusion_signals"}

# Per-category downstream metadata so the Weak Signal Quality Gates and
# Opportunity Radar can consume keywords, and so keywords can be ROUTED to the
# right collector. Fields:
#   beiersdorf_category — portfolio space the signal maps to
#   novelty_trigger     — spec trigger this set primarily probes
#   primary_source      — default collector routing (trends|social|reviews|science|regional)
#   signal_state        — weak_emerging | mature | competitive_watch
# Per-keyword refinements (length-based trends/social split, head-term demotion)
# are applied at export time in export_run_lists.py.
CATEGORY_META: dict[str, dict] = {
    "face_derma_barrier_signals":        {"beiersdorf_category": "face_derma", "novelty_trigger": "tension", "primary_source": "social", "signal_state": "weak_emerging"},
    "sun_care_spf_signals":              {"beiersdorf_category": "sun_care", "novelty_trigger": "tension", "primary_source": "social", "signal_state": "weak_emerging"},
    "body_care_signals":                 {"beiersdorf_category": "body_care", "novelty_trigger": "new_usage_occasion", "primary_source": "social", "signal_state": "weak_emerging"},
    "deodorant_signals":                 {"beiersdorf_category": "deodorant", "novelty_trigger": "new_usage_occasion", "primary_source": "social", "signal_state": "weak_emerging"},
    "lip_and_hand_signals":              {"beiersdorf_category": "lip_hand", "novelty_trigger": "new_usage_occasion", "primary_source": "social", "signal_state": "weak_emerging"},
    "wound_care_adhesive_signals":       {"beiersdorf_category": "wound_care", "novelty_trigger": "new_usage_occasion", "primary_source": "social", "signal_state": "weak_emerging"},
    "scalp_and_new_surface_signals":     {"beiersdorf_category": "scalp", "novelty_trigger": "new_audience", "primary_source": "social", "signal_state": "weak_emerging"},
    "ingredient_and_format_shift_signals": {"beiersdorf_category": "ingredient_format", "novelty_trigger": "new_combination", "primary_source": "social", "signal_state": "weak_emerging"},
    "life_stage_and_new_audience_signals": {"beiersdorf_category": "life_stage", "novelty_trigger": "new_audience", "primary_source": "social", "signal_state": "weak_emerging"},
    "usage_occasion_and_workaround_signals": {"beiersdorf_category": "cross_category", "novelty_trigger": "new_workaround", "primary_source": "social", "signal_state": "weak_emerging"},
    "tension_avoidance_and_unmet_need_signals": {"beiersdorf_category": "cross_category", "novelty_trigger": "new_tension", "primary_source": "social", "signal_state": "weak_emerging"},
    "emerging_language_and_weak_signal_phrases": {"beiersdorf_category": "cross_category", "novelty_trigger": "new_language", "primary_source": "trends", "signal_state": "emerging"},
    "adjacent_and_cross_domain_signals": {"beiersdorf_category": "adjacent", "novelty_trigger": "new_audience", "primary_source": "social", "signal_state": "weak_emerging"},
    "review_product_search_terms":       {"beiersdorf_category": "product_seed", "novelty_trigger": "none", "primary_source": "reviews", "signal_state": "mature"},
    "regulatory_and_safety_signals":     {"beiersdorf_category": "regulatory", "novelty_trigger": "new_tension", "primary_source": "trends", "signal_state": "emerging"},
    "technology_and_personalization_signals": {"beiersdorf_category": "technology", "novelty_trigger": "new_language", "primary_source": "trends", "signal_state": "emerging"},
    "mens_grooming_signals":             {"beiersdorf_category": "mens", "novelty_trigger": "new_audience", "primary_source": "social", "signal_state": "weak_emerging"},
    "luxury_prestige_signals":           {"beiersdorf_category": "luxury", "novelty_trigger": "new_tension", "primary_source": "social", "signal_state": "weak_emerging"},
    "underserved_conditions_signals":    {"beiersdorf_category": "derma_conditions", "novelty_trigger": "new_audience", "primary_source": "social", "signal_state": "weak_emerging"},
    "claims_language_signals":           {"beiersdorf_category": "claims", "novelty_trigger": "new_language", "primary_source": "social", "signal_state": "weak_emerging"},
    "science_and_ip_signals":            {"beiersdorf_category": "science", "novelty_trigger": "new_combination", "primary_source": "science", "signal_state": "emerging"},
    "regional_diffusion_signals":        {"beiersdorf_category": "regional", "novelty_trigger": "new_audience", "primary_source": "regional", "signal_state": "emerging"},
    "competitive_launch_and_startup_signals": {"beiersdorf_category": "competitive", "novelty_trigger": "none", "primary_source": "social", "signal_state": "competitive_watch"},
    "portfolio_whitespace_signals":      {"beiersdorf_category": "portfolio", "novelty_trigger": "new_audience", "primary_source": "social", "signal_state": "weak_emerging"},
    "ingestible_and_nutricosmetic_signals": {"beiersdorf_category": "nutricosmetic", "novelty_trigger": "new_combination", "primary_source": "social", "signal_state": "emerging"},
    "intimate_and_menopausal_intimate_signals": {"beiersdorf_category": "intimate_care", "novelty_trigger": "new_audience", "primary_source": "social", "signal_state": "weak_emerging"},
    "climate_and_environment_skin_signals": {"beiersdorf_category": "environmental", "novelty_trigger": "new_tension", "primary_source": "social", "signal_state": "emerging"},
    "neurocosmetic_and_skin_brain_signals": {"beiersdorf_category": "neurocosmetic", "novelty_trigger": "new_combination", "primary_source": "social", "signal_state": "emerging"},
    "digital_and_bluelight_aging_signals": {"beiersdorf_category": "environmental", "novelty_trigger": "new_language", "primary_source": "trends", "signal_state": "emerging"},
    "manual_additions": {"beiersdorf_category": "cross_category", "novelty_trigger": "new_language", "primary_source": "social", "signal_state": "weak_emerging"},
}

# Explicit shorten map for terms that were too long for Trends / retail search.
# Applied in build() before de-duplication.
TIGHTEN: dict[str, str] = {
    # 7-word social
    "how to repair barrier without buying products": "barrier repair without products",
    "sunscreen for oily acne prone no breakout": "oily acne sunscreen",
    "mineral sunscreen no white cast dark skin": "mineral sunscreen dark skin",
    "hand cream that isn't greasy for typing": "nongreasy hand cream typing",
    "azelaic acid over the counter high percent": "azelaic acid otc percent",
    "body lotion for face dry patch hack": "body lotion face hack",
    "lip balm for cuticles on the go": "lip balm cuticle hack",
    "why is there no us korean sunscreen": "us korean sunscreen gap",
    "why does mineral sunscreen leave white cast": "mineral sunscreen white cast",
    # 6-word social (question / stacked modifiers)
    "sensitive skin reacting to actives overload": "actives overload sensitive skin",
    "combination skin oily t zone barrier": "oily t zone barrier",
    "makeup separating oily skin skincare fix": "oily skin makeup separating",
    "sunscreen filters not approved in us": "us sunscreen filter ban",
    "sunscreen white cast on deeper skin": "sunscreen white cast deep skin",
    "sunscreen that doesn't break me out": "sunscreen breaks me out",
    "deodorant for sensitive underarms after shaving": "deodorant after shaving rash",
    "white marks deodorant on black clothes": "deodorant white marks clothes",
    "deodorant reaction after laser hair removal": "deodorant after laser rash",
    "hand cream that absorbs no grease": "fast absorb hand cream",
    "hand cream for nurses frequent washing": "nurse hand cream washing",
    "lip barrier damage from lip liner": "lip liner barrier damage",
    "wish there was fragrance free version": "fragrance free version missing",
    "affordable dupe for expensive derma cream": "derma cream affordable dupe",
    "gap in market sensitive acne prone": "sensitive acne prone gap",
    "fragrance free still says parfum confusion": "fragrance free parfum confusion",
    "skincare for darker skin tones hyperpigmentation": "dark skin hyperpigmentation skincare",
    "sunscreen for deep skin no ash": "sunscreen deep skin no ash",
    "kids using anti aging products concern": "kids anti aging concern",
    "layering sunscreen over serum pilling fix": "sunscreen serum pilling fix",
    "moisturizer to oil cleanse remove makeup": "moisturizer oil cleanse hack",
    "spot hydrocolloid over active pimple overnight": "hydrocolloid active pimple overnight",
    "occlusive over retinol to reduce irritation": "occlusive over retinol",
    "hemorrhoid cream for under eye bags": "hemorrhoid cream eye bags",
    "diaper rash cream for face redness": "diaper cream face redness",
    "zinc oxide for adult butt acne": "zinc oxide butt acne",
    "c section scar new mom skincare": "c section scar skincare",
    "loose skin after weight loss firming": "weight loss loose skin firming",
    "loose skin after rapid weight loss": "rapid weight loss loose skin",
    "red light therapy at home skin": "at home red light skin",
    "skin microbiome test kit at home": "at home microbiome test",
    "men sunscreen no white cast daily": "men daily sunscreen no cast",
    "high end skincare clinical proof demand": "prestige clinical proof demand",
    "new sunscreen filter brand launch us": "new sunscreen filter launch",
    "mass brand clinical derm line launch": "mass clinical derm launch",
    "body care brand face expansion launch": "body brand face launch",
    "men face wash post gym simple": "men post gym face wash",
    "eu approved sunscreen filters us ban": "eu sunscreen filters us",
    "azelaic acid instead of prescription": "azelaic acid otc alternative",
    "urea 10 percent for rough skin": "urea 10 percent cream",
    "zinc paste heavy sunscreen trad trend": "zinc paste sunscreen trend",
    "medicated lip balm cold sore": "medicated lip balm",
    "pore minimizing niacinamide serum": "niacinamide pore serum",
    "colloidal oatmeal eczema cream": "colloidal oatmeal cream",
    "pregnancy safe retinol alternative": "pregnancy retinol alternative",
    "benzoyl peroxide spot treatment": "benzoyl peroxide gel",
    "dark spot corrector tranexamic": "tranexamic dark spot serum",
    "non comedogenic mineral sunscreen": "non comedogenic sunscreen",
    "sport sunscreen sweat resistant": "sport sunscreen spf",
    "baby mineral sunscreen eczema": "baby eczema sunscreen",
    "retinol eye cream sensitive": "sensitive retinol eye cream",
    "aha exfoliant sensitive skin": "sensitive aha exfoliant",
}


def _tighten_keyword(kw: str, channel: str) -> str:
    """Shorten over-long probes; keep channel-appropriate length."""
    key = kw.strip().lower()
    if key in TIGHTEN:
        return TIGHTEN[key]
    words = kw.split()
    if channel == "reviews" and len(words) > 4:
        return " ".join(words[:4])
    if channel == "social_trends" and len(words) > 5:
        lowered = kw.lower()
        for prefix in ("why is there no ", "why does ", "how to "):
            if lowered.startswith(prefix):
                words = kw[len(prefix):].split()
                break
        if len(words) > 5:
            return " ".join(words[:5])
    return kw.strip()


def _channel_for(cat: str) -> str:
    if cat in REVIEW_CATEGORIES:
        return "reviews"
    if cat in SCIENCE_CATEGORIES:
        return "science"
    if cat in REGIONAL_CATEGORIES:
        return "regional_diffusion"
    return "social_trends"


DENYLIST_FILE = Path(__file__).with_name("denylist.json")
ADDITIONS_FILE = Path(__file__).with_name("additions.json")


def _load_denylist() -> set[str]:
    """Keywords the feedback loop retired (consistently 0-hit). Excluded at build.

    Format: {"keywords": [{"keyword": "...", ...}, ...]} or a bare list of strings.
    Remove an entry here to re-enable a keyword.
    """
    if not DENYLIST_FILE.exists():
        return set()
    d = json.loads(DENYLIST_FILE.read_text() or "{}")
    entries = d.get("keywords", d) if isinstance(d, dict) else d
    out: set[str] = set()
    for e in entries or []:
        kw = e.get("keyword") if isinstance(e, dict) else e
        if kw:
            out.add(str(kw).strip().lower())
    return out


def _load_additions() -> list[tuple]:
    """Easy path for anyone to add keywords WITHOUT editing Python.

    keywords/additions.json:
      {"additions": [
         {"keyword": "peptide sunscreen serum", "category": "sun_care_spf_signals"},
         {"keyword": "some new behavioral phrase"}   # -> manual_additions
      ]}
    A bare list of strings also works (all land in manual_additions).
    Known categories inherit their tags/channel automatically.
    """
    if not ADDITIONS_FILE.exists():
        return []
    d = json.loads(ADDITIONS_FILE.read_text() or "{}")
    items = d.get("additions", d) if isinstance(d, dict) else d
    groups: dict[str, list[str]] = {}
    for it in items or []:
        if isinstance(it, str):
            kw, cat = it, "manual_additions"
        else:
            kw = it.get("keyword")
            cat = it.get("category") or "manual_additions"
        if kw:
            groups.setdefault(cat, []).append(str(kw))
    return [(cat, f"{cat}_added", CONSUMER, kws) for cat, kws in groups.items()]


def build() -> dict:
    data: dict[str, list] = {}
    denylist = _load_denylist()
    all_sets = SETS + _load_additions()
    for cat, name, sources, keywords in all_sets:
        channel = _channel_for(cat)
        if channel == "social_trends":
            set_sources = [s for s in sources if "reviews" not in s.lower()]
        else:
            set_sources = sources
        # de-dup within a set, preserve order, lowercase-compare
        seen: set[str] = set()
        cleaned: list[str] = []
        for kw in keywords:
            k = _tighten_keyword(kw.strip(), channel)
            if k and k.lower() not in seen and k.lower() not in denylist:
                seen.add(k.lower())
                cleaned.append(k)
        if not cleaned:
            continue  # whole set retired by denylist
        meta = CATEGORY_META.get(cat, {})
        data.setdefault(cat, []).append({
            "name": name,
            "channel": channel,
            "beiersdorf_category": meta.get("beiersdorf_category", "unknown"),
            "novelty_trigger": meta.get("novelty_trigger", "unknown"),
            "primary_source": meta.get("primary_source", "social"),
            "signal_state": meta.get("signal_state", "weak_emerging"),
            "sources": set_sources,
            "keywords": cleaned,
        })

    categories = list(data.keys())
    files = [f"{i:02d}_{cat}.json" for i, cat in enumerate(categories, start=1)]
    return {
        "project": "Beiersdorf weak signal keyword library",
        "version": "4.0 (tagged + source-routed)",
        "design_notes": (
            "Behavior/novelty probes aligned to the Workflow-1 Weak Signal Quality "
            "Gates spec and the Beiersdorf Opportunity Radar qualification criteria. "
            "Keywords target new usage occasions, workarounds, audiences, tensions, "
            "combinations, and emerging language rather than brand pulse, category "
            "baselines, or competitor launches (which the gates discard). Per the "
            "Opportunity Radar, signals may originate OUTSIDE beauty (weight "
            "management, longevity, hormonal health, fitness, aesthetic medicine) as "
            "long as they carry a plausible Beiersdorf skin-health/claims/portfolio "
            "bridge -- see adjacent_and_cross_domain_signals. Keywords are kept "
            "specific enough to brief; bare generic labels (microbiome, anti-aging, "
            "wellness, personalization, sustainability) are intentionally excluded. "
            "Brand names appear only for off-label usage behavior. "
            "Each set has a 'channel': (1) social_trends -- behavioral/discourse "
            "probes for Google Trends / YouTube / social (safe to be specific); "
            "(2) reviews -- SHORT, product-findable seeds that resolve to real SKUs "
            "on Sephora/Ulta/iHerb/Amazon search (weak signal mined from review text, "
            "not the search term); (3) science -- mechanism/ingredient/IP terms for "
            "PubMed/patents (emerging-technology detection); (4) regional_diffusion -- "
            "where a trend starts before US adoption (EXCLUDE these in US-only runs). "
            "Do NOT feed social_trends phrases to review scrapers: they match no "
            "product and only burn discovery spend."
        ),
        "files": files,
        "categories": categories,
        "data": data,
    }


def main() -> None:
    out = Path(__file__).with_name("00_master_weak_signal_keywords.json")
    payload = build()
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")

    total = sum(len(s["keywords"]) for sets in payload["data"].values() for s in sets)
    uniq = len({k.lower() for sets in payload["data"].values() for s in sets for k in s["keywords"]})
    by_channel: dict[str, int] = {}
    for sets in payload["data"].values():
        for s in sets:
            by_channel[s["channel"]] = by_channel.get(s["channel"], 0) + len(s["keywords"])
    print(f"wrote {out}")
    print(f"categories: {len(payload['categories'])}")
    print(f"total keywords: {total} | globally unique: {uniq}")
    print(f"by channel: {by_channel}")
    for cat, sets in payload["data"].items():
        n = sum(len(s["keywords"]) for s in sets)
        ch = sets[0]["channel"]
        print(f"  [{ch:13}] {cat}: {n}")


if __name__ == "__main__":
    main()
