import os
import httpx

from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes
)

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
LYNX_KEY = os.getenv("LYNX_API_KEY")

API = "https://api.lynxmetrics.com/v1/bacbo-live/latest"


if not TOKEN:
    raise RuntimeError("TELEGRAM_BOT_TOKEN não configurado")

if not LYNX_KEY:
    raise RuntimeError("LYNX_API_KEY não configurado")


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🐘 ELEPHANTBET BAC BO IA PRO\n\n"
        "Sistema iniciado!\n"
        "Usa /teste para verificar a ligação à API."
    )


async def teste(update: Update, context: ContextTypes.DEFAULT_TYPE):

    await update.message.reply_text(
        "🔄 A consultar a API Bac Bo Live..."
    )

    try:
        async with httpx.AsyncClient(timeout=20) as client:

            response = await client.get(
                API,
                headers={"x-api-key": LYNX_KEY}
            )

        if response.status_code != 200:
            await update.message.reply_text(
                f"❌ Erro da API: HTTP {response.status_code}\n"
                f"{response.text[:500]}"
            )
            return

        data = response.json()

        await update.message.reply_text(
            "✅ API respondeu!\n\n"
            f"Dados recebidos:\n{str(data)[:2500]}"
        )

    except Exception as error:

        print("ERRO:", repr(error))

        await update.message.reply_text(
            "❌ Não foi possível consultar a API.\n"
            "Verifica a ligação e a chave."
        )


def main():

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("teste", teste))

    print("ELEPHANTBET BAC BO IA PRO iniciado!")

    app.run_polling()


if __name__ == "__main__":
    main()
