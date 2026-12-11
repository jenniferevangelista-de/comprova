"""The income statement: every amount next to the words that prove it."""

from __future__ import annotations

import html
from datetime import datetime

from .agent import Run, totals

SYM = {"BRL": "R$", "USD": "$", "KES": "KSh", "INR": "₹"}

T = {
    "pt": {
        "title": "Comprovante de renda",
        "worker": "Trabalhador(a)",
        "period": "Período",
        "made": "Gerado em",
        "proven": "Com comprovante",
        "declared": "Declarado (sem comprovante)",
        "total": "Total",
        "date": "Data",
        "payer": "Quem pagou",
        "amount": "Valor",
        "proof": "Prova (palavras exatas)",
        "src": "Arquivo",
        "skipped": "Não contado",
        "how": "Como ler: valores \"com comprovante\" vêm de prints de pagamento e citam o texto exato do print. "
        "Valores \"declarados\" vêm de áudios do próprio trabalhador, por exemplo pagamento em dinheiro, e estão separados. "
        "O mesmo pagamento enviado duas vezes é contado uma vez só. Dinheiro que o trabalhador enviou não conta como renda.",
        "foot": "Feito pelo Comprova com um modelo de IA aberto, rodando no aparelho. Exemplo com dados fictícios.",
    },
    "en": {
        "title": "Income statement",
        "worker": "Worker",
        "period": "Period",
        "made": "Made on",
        "proven": "With proof",
        "declared": "Declared (no proof)",
        "total": "Total",
        "date": "Date",
        "payer": "Paid by",
        "amount": "Amount",
        "proof": "Proof (exact words)",
        "src": "File",
        "skipped": "Not counted",
        "how": "How to read this: amounts \"with proof\" come from payment screenshots and quote the screenshot's exact text. "
        "\"Declared\" amounts come from the worker's own voice notes, for example cash, and are kept apart. "
        "The same payment sent twice counts once. Money the worker sent is not income.",
        "foot": "Made by Comprova with an open AI model, running on the device. Sample with fictional data.",
    },
}


def money(v: float, cur: str, lang: str) -> str:
    s = f"{v:,.2f}"
    if lang == "pt":
        s = s.replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{SYM.get(cur, cur + ' ')} {s}" if cur != "USD" else f"${s}"


def render_html(run: Run, *, worker: str, period: str, lang: str = "pt") -> str:
    t = T[lang]
    e = html.escape
    rows = []
    for kind in ("proven", "declared"):
        ps = [p for p in run.payments if p.kind == kind]
        if not ps:
            continue
        rows.append(f"<tr class='sec'><td colspan='5'>{t[kind]}</td></tr>")
        for p in sorted(ps, key=lambda p: (p.date or "9999", p.source_id)):
            src = run.sources[p.source_id]
            rows.append(
                f"<tr><td>{e(p.date or '—')}</td><td>{e(p.payer or '—')}</td>"
                f"<td class='num'>{money(p.amount, p.currency, lang)}</td>"
                f"<td class='q'>“{e(p.quote)}”</td><td class='src'>{e(src.path.name)}</td></tr>"
            )
    tot = totals(run)
    tot_html = "".join(
        f"<div class='tot'><b>{cur}</b> · {t['proven']}: <b>{money(v['proven'], cur, lang)}</b>"
        f" · {t['declared']}: {money(v['declared'], cur, lang)}"
        f" · {t['total']}: {money(v['proven'] + v['declared'], cur, lang)}</div>"
        for cur, v in tot.items()
    )
    skipped = "".join(
        f"<li><code>{e(str(r['args'].get('source_id', '')))}</code> — {e(r['why'])}</li>"
        for r in run.rejected
        if r["tool"] == "record_payment" and ("SENT" in r["why"] or "already recorded" in r["why"])
    )
    review = ""
    if run.review:
        head = "Para uma pessoa conferir (não somado)" if lang == "pt" else "For a person to check (not counted)"
        review = f"<h3>{head}</h3><ul>" + "".join(
            f"<li><code>{e(sid)}</code> ({e(run.sources[sid].path.name)}) — {e(why)}</li>" for sid, why in run.review.items()
        ) + "</ul>"
    return f"""<!doctype html><html lang="{lang}"><meta charset="utf-8"><title>{t['title']}</title>
<style>
body{{font:15px/1.45 system-ui,sans-serif;max-width:980px;margin:32px auto;color:#1d2433;padding:0 16px}}
h1{{margin:0 0 4px}} .meta{{color:#556}} table{{width:100%;border-collapse:collapse;margin-top:18px}}
td,th{{border-bottom:1px solid #e3e6ee;padding:8px 6px;text-align:left;vertical-align:top}}
th{{font-size:12px;text-transform:uppercase;color:#667}} .num{{white-space:nowrap;font-weight:600}}
.q{{font-family:ui-monospace,monospace;font-size:13px;color:#344}} .src{{font-size:12px;color:#778}}
tr.sec td{{background:#f3f5fa;font-weight:700}} .tot{{margin-top:14px;font-size:16px}}
.how{{background:#fffbe8;border:1px solid #f0e2a0;padding:10px 12px;border-radius:8px;margin-top:18px}}
.foot{{color:#889;font-size:12px;margin-top:24px}}
</style>
<h1>{t['title']}</h1>
<div class="meta">{t['worker']}: <b>{e(worker)}</b> · {t['period']}: <b>{e(period)}</b> · {t['made']}: {datetime.now():%Y-%m-%d}</div>
{tot_html}
<table><tr><th>{t['date']}</th><th>{t['payer']}</th><th>{t['amount']}</th><th>{t['proof']}</th><th>{t['src']}</th></tr>
{''.join(rows)}</table>
{f"<h3>{t['skipped']}</h3><ul>{skipped}</ul>" if skipped else ""}
{review}
<div class="how">{t['how']}</div>
<div class="foot">{t['foot']}</div>
</html>"""
