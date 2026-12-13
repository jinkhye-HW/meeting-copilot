"""Prep documents for the demo Knowledge base (fictional customer Bank Nusantara), in the formats people really upload.
Run on the server (python-docx, python-pptx, LibreOffice): .venv/bin/python build_docs.py docs/"""
import pathlib, subprocess, sys

from docx import Document
from pptx import Presentation
from pptx.util import Pt

OUT = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "docs"); OUT.mkdir(parents=True, exist_ok=True)


def docx(name, title, sections):
    d = Document(); d.add_heading(title, 0)
    for h, paras in sections:
        d.add_heading(h, 1)
        for p in paras: d.add_paragraph(p[2:], style="List Bullet") if p.startswith("- ") else d.add_paragraph(p)
    d.save(OUT / name); return OUT / name


# 1. Solution overview (Chinese, Word)
docx("Bank Nusantara 贷款文件智能预审方案概述.docx", "Bank Nusantara 贷款文件智能预审方案概述", [
    ("客户痛点", ["- SME 贷款团队每份申请人工预审约 2 天（银行流水、SSM 注册文件、税单）。",
              "- 上季度约 11,000 份申请，量持续上涨；Hari Raya 期间业务量约为平时 3 倍。"]),
    ("方案", ["基于 openJiuwen 智能体平台 + 昇腾 Atlas 服务器，自动抽取字段、交叉核对、生成预审意见，信贷员只看异常项。"]),
    ("部署与数据驻留", ["- 全本地部署在银行自有数据中心，运行于 Huawei Cloud Stack 8.5，不连接任何外部云（包括华为新加坡云）。",
                "- 所有客户数据和日志留在马来西亚境内，满足 BNM RMiT 数据驻留要求。",
                "- 模型更新：由华为工程师现场离线安装，不通过网络推送。"]),
    ("性能与容量", ["- 标准配置：2 台 Atlas 800 推理服务器，支持 200 个并发预审任务。",
               "- 峰值方案：Hari Raya 等 3 倍峰值时可临时扩到 4 台，或按优先级排队处理。"]),
    ("参考案例", ["- 印尼某区域银行：同一预审工作流，单份预审时间从 2 天降到约 3 小时，字段抽取准确率 96%。"]),
])

# 2. Commercial guidelines (English, PDF) - internal rules the price question card relies on
g = docx("Commercial Guidelines - Bank Nusantara.docx", "Commercial Guidelines - Bank Nusantara (internal)", [
    ("In customer meetings", ["- Do not quote prices, ranges or discounts in a meeting. Say a formal commercial proposal will follow.",
                              "- The account manager sends the formal proposal within 5 working days after the PoC scope is agreed."]),
    ("Discount authority", ["- Account manager: up to 10% off list price.", "- 10% to 15%: rep office approval.",
                            "- Above 15%: regional (地区部) approval, allow 2 weeks.", "- Early-signing discounts are not pre-approved for this account."]),
    ("Commercial model", ["- Annual subscription licence per server, plus support.", "- Year-2 onwards support: 18% of the licence fee per year.",
                          "- PoC: free of charge for 4 weeks; hardware on loan."]),
])
subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", str(OUT), str(g)], check=True, capture_output=True); g.unlink()

# 3. PoC plan (bilingual, PowerPoint)
p = Presentation()
for title, lines in [
    ("Bank Nusantara PoC Plan · PoC 计划", ["AI loan-document pre-review · 贷款文件智能预审", "Draft for the scoping meeting"]),
    ("Timeline · 时间", ["4 weeks, starting 12 January 2027 (delivery team available from 12 Jan)", "Week 1: install on-prem environment · 安装本地环境",
                       "Weeks 2-3: run 500 masked applications from the bank · 跑 500 份脱敏样本", "Week 4: results report and review · 出报告"]),
    ("Success criteria · 成功标准", ["Pre-review time per file: from 2 days to 4 hours or less", "Field extraction accuracy: 95% or higher",
                                    "Load test at 3x normal volume (Hari Raya peak)", "No data leaves the bank's data centre"]),
    ("Sign-off · 验收", ["PoC sign-off by the bank's COO (to be confirmed)", "Bank team: Digital Banking, IT Security (CISO), IT Procurement"]),
]:
    s = p.slides.add_slide(p.slide_layouts[1]); s.shapes.title.text = title
    tf = s.placeholders[1].text_frame; tf.text = lines[0]
    for l in lines[1:]: tf.add_paragraph().text = l
    for para in tf.paragraphs: para.font.size = Pt(20)
p.save(OUT / "Bank Nusantara PoC Plan.pptx")

# 4. Account profile + goals (Chinese, Markdown) - the "Goals" section feeds the not-covered-yet card
(OUT / "Bank Nusantara 客户档案.md").write_text("""# Bank Nusantara 客户档案（内部）

## 本次会议目标 Goals
- 确认 PoC 范围和启动日期。
- 问清楚 PoC 最终由谁签字验收（我们认为是 COO Encik Hafiz，但还没见过）。
- 确认峰值并发需求，写进 PoC 成功标准。

## 关键人
- Aisyah Rahman，Head of Digital Banking：项目推动者，希望尽快启动，需要参考客户电话帮她内部说服。
- Kumar Selvam，CISO：最关心数据驻留和 RMiT 合规，可能是最大阻力。我们承诺 12 月 5 日前给他 RMiT 合规对照表。
- Daniel Tan，IT 采购：关心商务模式，会追问价格和折扣。
- Encik Hafiz bin Osman，COO：预计是最终签字人，尚未接触。

## 竞争
- 一家美国 SaaS 厂商在推新加坡托管方案，价格低，但数据出境，这是我们的主要差异点。

## 预算
- 银行财年预算 3 月批，PoC 最好 2 月底前出结果。
""", encoding="utf-8")

# 5. Reference case (English, Markdown)
(OUT / "Reference case - Indonesian regional bank.md").write_text("""# Reference case: regional bank in Indonesia (anonymised)

- Same AI pre-review workflow for SME loan documents, deployed on-premise.
- Pre-review time per file: from 2 days to about 3 hours.
- Field extraction accuracy: 96% on 2,000 production files.
- PoC took 4 weeks; production rollout 3 months after PoC.
- The bank agreed to take reference calls from other banks in the region; arrange through the Huawei account team two weeks ahead.
""", encoding="utf-8")
print(sorted(x.name for x in OUT.iterdir()))
