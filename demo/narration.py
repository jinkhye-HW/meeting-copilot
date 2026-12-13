"""Chinese voice-over for the demo video, one entry per scene, in order. Plain description of what is on screen, no sales talk.
edit.py turns each line into speech (edge-tts) and a burned-in subtitle, and fits the scene's footage around it."""

VOICE, RATE = "zh-CN-YunyangNeural", "+0%"

SCENES = [
    ("intro", "会议助手，基于 openJiuwen 智能体平台。演示场景：华为马来西亚团队和客户 Bank Nusantara 开 PoC 范围确认会。"),
    ("kb", "会前，把方案、报价规则、PoC 计划、客户档案放进知识库。之前两次会议的录音，也已经自动转写、入库。"),
    ("prep", "在会前准备里写下议程，生成简报。上次会议答应客户、还没完成的事，会自动列出来。"),
    ("live1", "开会。客户说英文，字幕直接显示中文；会中助手同时听着整场对话。"),
    ("card_answer", "客户 CISO 问数据会不会出境。同事还在犹豫，助手已经从方案文档里找到答案，并注明出处。"),
    ("card_followup", "还没等客户问起，助手先提醒：上次答应的 RMiT 合规对照表还没发出。"),
    ("card_peak", "客户提到开斋节业务量会翻三倍，助手从 PoC 计划里找出峰值方案。"),
    ("card_price", "采购问价格。按报价规则，会上不报价；助手给出可以说的话，并提醒折扣不能当场答应。"),
    ("card_missing", "会议快结束，议程里的签字人还没问，助手提醒补上。右上角的议程，按讨论进度自动勾选。"),
    ("after", "会后，录音自动区分说话人，按声纹认出见过的人；没认出的，填一次名字，下次就能认出。点任意一句就能回放。"),
    ("notes", "纪要自动生成：决定、行动项、负责人和截止时间，以及一封纪要邮件。说一句“改成英文”，就能直接改写。"),
    ("ask", "跨会议提问：我们答应了客户什么？回答带引用，点开直接跳到会议里的原话。"),
    ("studio", "纪要、简报、问答这些流程，都在 openJiuwen AgentStudio 里用工作流搭建：大模型负责理解和写作，规则放在代码节点里。"),
    ("outro", "会前准备，会中提醒，会后跟进。会议助手。"),
]
