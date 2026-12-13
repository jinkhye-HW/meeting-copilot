"""Demo story (fictional): Huawei Malaysia sells an on-prem AI loan-document pre-review to Bank Nusantara.
Three meetings: two earlier ones go into the library (seed.py), the third is the live demo (make_audio.py -> stage.html).
Each line: (speaker, text, gap) - gap = seconds of silence before it; negative = starts that much before the previous line ends (talk-over)."""

PEOPLE = {  # id: (name, organisation, edge-tts voice, rate, far) - far = sits away from the mic (quieter, duller)
    "chen":   ("陈磊", "华为 · 客户经理", "zh-CN-YunxiNeural", "+4%", False),
    "wang":   ("王工", "华为 · 解决方案专家", "zh-CN-YunjianNeural", "-8%", True),
    "li":     ("李娜", "华为 · 交付经理", "zh-CN-XiaoxiaoNeural", "+6%", False),
    "aisyah": ("Aisyah Rahman", "Bank Nusantara · Digital Banking", "en-SG-LunaNeural", "+2%", False),
    "kumar":  ("Kumar Selvam", "Bank Nusantara · CISO", "en-IN-PrabhatNeural", "+0%", False),
    "daniel": ("Daniel Tan", "Bank Nusantara · IT Procurement", "en-SG-WayneNeural", "+5%", False),
}

# 25 Nov: first call with the bank. Customer pain, RMiT worry, three promises.
DISCOVERY = ("Bank Nusantara discovery call", "20261125-100000", [
    ("chen", "Okay, I think everyone's here. Thank you Aisyah for making the time. 嗯, maybe you can start with what's hurting the most today?", 0),
    ("aisyah", "Sure. So our SME loan team, they spend about two days just pre-checking documents before a credit officer even looks at the file. Bank statements, SSM forms, tax returns. It's all manual.", 0.6),
    ("aisyah", "And the volume keeps going up. Last quarter we had around eleven thousand applications.", 0.4),
    ("chen", "Two days per file, okay. 王工, 这个跟印尼那个案子差不多吧？", 0.5),
    ("wang", "嗯，对，差不多。印尼那家银行，就是，原来也是两天，后来做到三个小时左右。", 0.4),
    ("chen", "So a similar bank in Indonesia went from two days to about three hours with the same workflow.", 0.5),
    ("kumar", "That sounds good, but I have to be honest, my first concern is data. Under RMiT we cannot just send customer documents to some cloud outside Malaysia.", 0.7),
    ("wang", "That, um, that is fine. We can deploy... fully on-premise. In your data centre.", 0.5),
    ("kumar", "Then I need to see a proper compliance mapping. Each RMiT clause, and how your solution meets it. Before we go any further.", 0.5),
    ("chen", "Understood. 王工, 那个 RMiT 的 mapping 你那边能出吧？", 0.4),
    ("wang", "能出，能出。嗯，给我一周多吧，十二月五号之前发过去。", 0.4),
    ("chen", "Kumar, we will send you the RMiT compliance mapping by the fifth of December.", 0.4),
    ("daniel", "And from procurement side, if this goes to a PoC, we need to know the commercial model early. Licence, support, all that.", 0.8),
    ("chen", "Of course. Let's first agree the PoC scope, then I'll come back with the commercial proposal.", 0.4),
    ("aisyah", "Could we also talk to the Indonesian bank? A reference call would really help me internally.", 0.6),
    ("chen", "Yes, I will arrange a reference call with them, hopefully before the end of December.", 0.4),
    ("aisyah", "Great. And we'll prepare some masked sample files for you. Maybe five hundred applications.", 0.5),
    ("chen", "Perfect. Thank you all.", 0.4),
])

# 4 Dec: internal prep, Chinese only. PoC length, discount rule, delivery start date.
INTERNAL = ("内部对齐：Bank Nusantara PoC", "20261204-150000", [
    ("chen", "好，我们快速对一下。下周跟 Bank Nusantara 开 PoC 范围的会，有几个事情要先统一口径。", 0),
    ("li", "PoC 的话，我这边评估下来是四周。第一周装环境，第二第三周跑他们那五百份样本，第四周出报告。", 0.6),
    ("wang", "四周……嗯，其实我觉得可以压一压，但是，算了，按四周报吧，稳一点。", 0.5),
    ("li", "而且人的话，我这边最早一月十二号才能进场，年底那几个项目都压着。", 0.4),
    ("chen", "行，那就是一月十二号开始，四周。价格这块大家注意啊，会上不要报价。", 0.5),
    ("chen", "折扣超过百分之十五要走地区部审批，我这边最多给到百分之十，十到十五是代表处批。", 0.3),
    ("wang", "嗯嗯。那个，客户 CISO 要的那个 RMiT mapping，我还在弄，还差几条。", 0.6),
    ("chen", "那个上次答应了五号之前给，你抓紧。", 0.3),
    ("wang", "好好，我尽量。", -0.2),
    ("chen", "还有一个，我们到现在还不知道谁最后拍板。Aisyah 是推动的，但签字的应该是 COO，Encik Hafiz，我们还没见过。", 0.6),
    ("li", "那下次会上要问一下。", 0.4),
    ("chen", "对，下次一定要问出来。", 0.3),
])

# Live demo meeting (date set when recorded). Every copilot card has a planted trigger, marked [card].
LIVE = ("Bank Nusantara PoC 范围确认", None, [
    ("chen", "Okay, good afternoon everyone. Thanks for joining again. 嗯, today we want to agree the PoC scope and the timeline.", 0),
    ("aisyah", "Good afternoon. Yes, we are quite keen to get started actually.", 0.6),
    ("wang", "那个……陈磊，我这边麦克风，嗯，能听到吧？", 0.5),
    ("chen", "能听到能听到。", -0.3),
    # [answer] data residency, answer from the solution doc
    ("kumar", "Before we talk about scope, one question from me. During the PoC, does any data or any model update go out to a public cloud in Singapore?", 0.7),
    ("chen", "嗯……王工？", 0.6),
    ("wang", "呃，这个，就是说……我们这个是，嗯……", 0.5),
    ("chen", "No, everything stays in your data centre. It runs fully on-premise, and model updates are installed offline by our engineers on site.", 3.5),
    ("kumar", "Okay. That's what I need to hear.", 0.4),
    # [ask] a hinted need, the copilot suggests a follow-up question
    ("aisyah", "On scope, the five hundred sample files are ready. And one thing, our volume triples during Hari Raya, so the system must cope with peaks.", 0.8),
    # [heads-up] Wang says two weeks; docs and internal meeting say four weeks from 12 Jan
    ("wang", "嗯，五百份的话，其实，那个……我觉得两周应该就能跑完吧，两周差不多。", 0.7),
    ("aisyah", "Sorry, two weeks? That would be great.", 1.5),
    ("chen", "王工，我们上次说的是四周啊……", 6.0),
    ("wang", "啊对对对，四周，四周。", -0.2),
    ("chen", "Sorry, let me correct that. The PoC is four weeks, starting the twelfth of January. Week one is setup, then two weeks on your files, and a report in week four.", 0.6),
    # [follow-up] the compliance mapping promised for 5 Dec is still open
    ("kumar", "Fine. By the way, last time you promised me the RMiT compliance mapping. I haven't received anything yet.", 0.8),
    ("wang", "嗯，那个还在……还差几条，我这周……", 0.6),
    ("chen", "Apologies Kumar. It's nearly done, we will send it to you this Friday.", 2.5),
    # [answer] price question: rule is no prices in the meeting
    ("daniel", "From procurement, can you give us a rough number today? Licence per year, and what's the discount if we sign before March?", 0.9),
    ("chen", "嗯……", 0.5),
    ("li", "陈磊，这个……能说吗？", 0.3),
    ("chen", "Daniel, let's agree the PoC scope first, then I'll send you a formal commercial proposal next week.", 3.0),
    ("daniel", "Okay, next week is fine.", 0.4),
    # wrap-up without asking who signs off -> [missing]
    ("aisyah", "Alright, I think we're aligned. Twelfth of January, four weeks, five hundred applications.", 0.7),
    ("chen", "Yes. 那我们今天差不多就到这里？", 0.5),
    ("li", "嗯，我这边没问题。", 0.4),
    ("aisyah", "Okay. Thank you, Chen Lei. Talk soon.", 6.0),
])
