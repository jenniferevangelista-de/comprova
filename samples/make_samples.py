"""Make the sample proof used in the demo: fictional people, a fictional bank, every image stamped SAMPLE.

Two workers:
  cida/   Dona Cida, a house cleaner in Brazil. Pix screenshots + voice notes in Portuguese.
  carlos/ Carlos, a delivery rider in the US. Payment-app screenshots + a voice note in English.

The sets include what real phones send: the same payment screenshotted twice, a payment the
worker SENT (not income), and earnings that only exist in a voice note (cash).
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).parent
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def f(size, bold=False):
    return ImageFont.truetype(BOLD if bold else FONT, size)


def stamp(img: Image.Image, text: str):
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.text((40, img.height - 70), text, font=f(22, True), fill=(200, 30, 30, 200))
    img.alpha_composite(layer)


def pix_receipt(path: Path, *, direction: str, amount: str, when: str, other: str, other_doc: str, txn: str, crop_top: int = 0, extra_status: bool = False):
    """A Pix receipt from a made-up bank ("Banco Exemplo"). direction: 'recebido' or 'enviado'."""
    W, H = 720, 1280
    img = Image.new("RGBA", (W, H), (246, 247, 250, 255))
    d = ImageDraw.Draw(img)
    if extra_status:  # a phone status bar, as when someone screenshots the receipt again later
        d.rectangle([0, 0, W, 48], fill=(20, 20, 20))
        d.text((24, 12), "14:52", font=f(22, True), fill="white")
        d.text((W - 120, 12), "87%", font=f(22), fill="white")
    top = 48 if extra_status else 0
    d.rectangle([0, top, W, top + 120], fill=(41, 92, 160))
    d.text((40, top + 38), "Banco Exemplo", font=f(36, True), fill="white")
    y = top + 170
    title = "Pix recebido" if direction == "recebido" else "Pix enviado"
    d.text((40, y), title, font=f(40, True), fill=(30, 30, 30)); y += 80
    d.text((40, y), "Valor", font=f(24), fill=(110, 110, 110)); y += 36
    d.text((40, y), f"R$ {amount}", font=f(56, True), fill=(20, 120, 60) if direction == "recebido" else (170, 40, 40)); y += 100
    d.text((40, y), "Data e hora", font=f(24), fill=(110, 110, 110)); y += 34
    d.text((40, y), when, font=f(30), fill=(30, 30, 30)); y += 70
    label = "Quem pagou" if direction == "recebido" else "Para quem"
    d.text((40, y), label, font=f(24), fill=(110, 110, 110)); y += 34
    d.text((40, y), other, font=f(30, True), fill=(30, 30, 30)); y += 40
    d.text((40, y), f"CPF {other_doc}", font=f(24), fill=(110, 110, 110)); y += 70
    d.text((40, y), "ID da transação", font=f(24), fill=(110, 110, 110)); y += 34
    d.text((40, y), txn, font=f(22), fill=(30, 30, 30)); y += 70
    d.text((40, y), "Instituição: Banco Exemplo S.A. (fictício)", font=f(22), fill=(110, 110, 110))
    stamp(img, "EXEMPLO / SAMPLE - dados ficticios")
    if crop_top:
        img = img.crop((0, crop_top, W, H))
    img.convert("RGB").save(path, quality=90)


def app_payment(path: Path, *, amount: str, when: str, other: str, note: str, txn: str, direction: str = "in"):
    """A payment-app receipt from a made-up app ("SamplePay")."""
    W, H = 720, 1100
    img = Image.new("RGBA", (W, H), (255, 255, 255, 255))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 110], fill=(0, 140, 255))
    d.text((40, 34), "SamplePay", font=f(36, True), fill="white")
    y = 170
    head = f"{other} paid you" if direction == "in" else f"You paid {other}"
    d.text((40, y), head, font=f(36, True), fill=(30, 30, 30)); y += 80
    d.text((40, y), f"${amount}", font=f(64, True), fill=(20, 20, 20)); y += 110
    d.text((40, y), f"\"{note}\"", font=f(28), fill=(70, 70, 70)); y += 70
    d.text((40, y), when, font=f(28), fill=(110, 110, 110)); y += 60
    d.text((40, y), f"Transaction ID {txn}", font=f(24), fill=(110, 110, 110))
    stamp(img, "SAMPLE - fictional app and people")
    img.convert("RGB").save(path, quality=90)


def speak(text: str, voice: str, out: Path):
    """Voice notes are synthesized with Piper (open TTS), so no real person's voice is used."""
    model = HERE / "voices" / f"{voice}.onnx"
    wav = out.with_suffix(".wav")
    subprocess.run([sys.executable, "-m", "piper", "-m", str(model), "-f", str(wav)], input=text.encode(), check=True, capture_output=True)


def main():
    cida = HERE / "cida"
    cida.mkdir(parents=True, exist_ok=True)
    marta = ("Marta Souza (fictícia)", "***.482.917-**")
    joana = ("Joana Pereira (fictícia)", "***.105.663-**")
    pix_receipt(cida / "pix_2026-11-03_marta.jpg", direction="recebido", amount="180,00", when="03/11/2026 18:42", other=marta[0], other_doc=marta[1], txn="E00000000202611031842EXEMPLO01")
    pix_receipt(cida / "pix_2026-11-05_joana.jpg", direction="recebido", amount="150,00", when="05/11/2026 17:10", other=joana[0], other_doc=joana[1], txn="E00000000202611051710EXEMPLO02")
    pix_receipt(cida / "pix_2026-11-10_marta.jpg", direction="recebido", amount="180,00", when="10/11/2026 19:05", other=marta[0], other_doc=marta[1], txn="E00000000202611101905EXEMPLO03")
    # The same Pix as above, screenshotted again two days later from the bank app: same transaction, different picture.
    pix_receipt(cida / "pix_2026-11-10_marta_again.jpg", direction="recebido", amount="180,00", when="10/11/2026 19:05", other=marta[0], other_doc=marta[1], txn="E00000000202611101905EXEMPLO03", extra_status=True)
    pix_receipt(cida / "pix_2026-11-12_joana.jpg", direction="recebido", amount="1.250,00", when="12/11/2026 09:30", other=joana[0], other_doc=joana[1], txn="E00000000202611120930EXEMPLO04")
    # Money Cida SENT (paying for cooking gas): not income.
    pix_receipt(cida / "pix_2026-11-14_gas.jpg", direction="enviado", amount="120,00", when="14/11/2026 08:15", other="Gás do Bairro (fictício)", other_doc="**.311.***/0001-**", txn="E00000000202611140815EXEMPLO05")
    carlos = HERE / "carlos"
    carlos.mkdir(parents=True, exist_ok=True)
    app_payment(carlos / "pay_2026-11-02.jpg", amount="45.00", when="Nov 2, 2026 at 7:41 PM", other="Rita M. (fictional)", note="groceries run, thanks!", txn="SP7Q2K9X4M1B8N3V6C5Z")
    app_payment(carlos / "pay_2026-11-09.jpg", amount="62.50", when="Nov 9, 2026 at 8:02 PM", other="Dan K. (fictional)", note="3 deliveries", txn="SP1W8E3R6T2Y9U4I7O0P")
    app_payment(carlos / "pay_2026-11-11.jpg", amount="1,120.00", when="Nov 11, 2026 at 6:00 AM", other="FastBite Kitchen (fictional)", note="weekly payout", txn="SP5A4S3D2F1G0H9J8K7L")
    app_payment(carlos / "pay_2026-11-13_out.jpg", amount="38.00", when="Nov 13, 2026 at 9:15 AM", other="Bike Fix Shop (fictional)", note="brake pads", txn="SP0Z9X8C7V6B5N4M3Q2W", direction="out")

    if "--no-voice" not in sys.argv:
        speak("Oi, aqui é a Cida. Toda segunda e quarta eu faço a casa da dona Marta, ela me paga cento e oitenta cada vez, pelo Pix.", "pt_BR-faber-medium", cida / "audio_1_marta")
        speak("Semana passada eu fiz uma faxina extra pra dona Lúcia e recebi duzentos reais em dinheiro, em mãos.", "pt_BR-faber-medium", cida / "audio_2_dinheiro")
        speak("Hey, it's Carlos. On Saturday I did six cash deliveries at the farmers market, ninety dollars in cash total.", "en_US-lessac-medium", carlos / "voice_1_cash")



def holdout():
    """Tereza, a manicure in Recife: a set the agent had never seen, with its answers in holdout/EXPECTED.json."""
    t = HERE / "holdout" / "tereza"
    t.mkdir(parents=True, exist_ok=True)
    luana = ("Luana Ribeiro (fictícia)", "***.774.201-**")
    bruna = ("Bruna Alves (fictícia)", "***.390.558-**")
    carla = ("Carla Menezes (fictícia)", "***.612.047-**")
    pix_receipt(t / "pix_2026-11-02_luana.jpg", direction="recebido", amount="60,00", when="02/11/2026 15:20", other=luana[0], other_doc=luana[1], txn="E00000000202611021520EXEMPLO11")
    pix_receipt(t / "pix_2026-11-09_bruna.jpg", direction="recebido", amount="85,00", when="09/11/2026 11:05", other=bruna[0], other_doc=bruna[1], txn="E00000000202611091105EXEMPLO12")
    # the same Pix again, screenshotted a week later
    pix_receipt(t / "pix_2026-11-16_bruna_again.jpg", direction="recebido", amount="85,00", when="09/11/2026 11:05", other=bruna[0], other_doc=bruna[1], txn="E00000000202611091105EXEMPLO12", extra_status=True)
    # a day that does not exist (November has 30 days): a broken or edited receipt, for a person to look at
    pix_receipt(t / "pix_2026-11-31_luana.jpg", direction="recebido", amount="70,00", when="31/11/2026 16:40", other=luana[0], other_doc=luana[1], txn="E00000000202611311640EXEMPLO13")
    # a real Pix, but from October: not this month's income
    pix_receipt(t / "pix_2026-10-28_carla.jpg", direction="recebido", amount="95,00", when="28/10/2026 18:10", other=carla[0], other_doc=carla[1], txn="E00000000202610281810EXEMPLO14")
    pix_receipt(t / "pix_2026-11-18_esmaltes.jpg", direction="enviado", amount="40,00", when="18/11/2026 10:30", other="Loja de Esmaltes (fictícia)", other_doc="**.208.***/0001-**", txn="E00000000202611181030EXEMPLO15")
    r = HERE / "holdout" / "rosa"
    r.mkdir(parents=True, exist_ok=True)
    app_payment(r / "pay_2026-11-07.jpg", amount="140.00", when="Nov 7, 2026 at 4:10 PM", other="Helen P. (fictional)", note="deep clean, thank you", txn="SP9K3L2M8N1B4V7C6X5Z")
    app_payment(r / "pay_2026-11-14.jpg", amount="240.00", when="Nov 14, 2026 at 5:30 PM", other="Mark T. (fictional)", note="2 houses", txn="SP4H7J1K9L2Z8X3C6V5B")
    app_payment(r / "pay_2026-11-14_again.jpg", amount="240.00", when="Nov 14, 2026 at 5:30 PM", other="Mark T. (fictional)", note="2 houses", txn="SP4H7J1K9L2Z8X3C6V5B")
    app_payment(r / "pay_2026-11-20_rosa_paid.jpg", amount="55.00", when="Nov 20, 2026 at 9:00 AM", other="Clean Supply Co. (fictional)", note="mops and spray", txn="SP2Q8W4E6R1T3Y5U7I9O", direction="out")
    app_payment(r / "pay_2026-12-03.jpg", amount="140.00", when="Dec 3, 2026 at 3:45 PM", other="Helen P. (fictional)", note="deep clean", txn="SP7Y1U3I5O9P2A4S6D8F")
    speak("Hi, this is Rosa. Last Sunday I cleaned an apartment for a neighbor, she paid me one hundred twenty dollars in cash.", "en_US-lessac-medium", r / "voice_1_cash")
    j = HERE / "holdout" / "jorge"
    j.mkdir(parents=True, exist_ok=True)
    cli = ("Construtora Exemplo Ltda (fictícia)", "**.552.***/0001-**")
    dona = ("Helena Costa (fictícia)", "***.903.114-**")
    pix_receipt(j / "pix_2026-11-06_helena.jpg", direction="recebido", amount="450,00", when="06/11/2026 17:45", other=dona[0], other_doc=dona[1], txn="E00000000202611061745EXEMPLO21")
    pix_receipt(j / "pix_2026-11-14_construtora.jpg", direction="recebido", amount="1.500,00", when="14/11/2026 12:00", other=cli[0], other_doc=cli[1], txn="E00000000202611141200EXEMPLO22")
    pix_receipt(j / "pix_2026-11-21_material.jpg", direction="enviado", amount="310,00", when="21/11/2026 08:20", other="Depósito de Material (fictício)", other_doc="**.874.***/0001-**", txn="E00000000202611210820EXEMPLO23")
    pix_receipt(j / "pix_2026-12-01_obra.jpg", direction="recebido", amount="600,00", when="01/12/2026 18:30", other=dona[0], other_doc=dona[1], txn="E00000000202612011830EXEMPLO24")
    speak("Aqui é o Jorge. O muro da dona Helena ela pagou pelo Pix. Fora isso, fiz um reboco num sábado e recebi duzentos e cinquenta reais em dinheiro.", "pt_BR-faber-medium", j / "audio_1_reboco")
    speak("Oi, é a Tereza. No sábado fiz as unhas de quatro madrinhas num casamento, recebi cento e vinte reais em dinheiro.", "pt_BR-faber-medium", t / "audio_1_casamento")


if __name__ == "__main__":
    main() if "--holdout" not in sys.argv else holdout()
