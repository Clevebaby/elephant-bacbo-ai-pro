import os
import httpx
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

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
"Sistema de diagnóstico iniciado.\n"
"Usa /teste para consultar a última jogada."
)

async def teste(update: Update, context: ContextTypes.DEFAULT_TYPE):
await update.message.reply_text("🔄 A consultar a API Bac Bo Live...")

try:
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.get(
            API,
            headers={"x-api-key": LYNX_KEY}
        )

    if response.status_code != 200:
        await update.message.reply_text(
            f"❌ Erro da API: HTTP {response.status_code}\n"
            f"Resposta: {response.text[:500]}"
        )
        return

    result = response.json().get("data")

    if not result:
        await update.message.reply_text(
            "⚠️ A API respondeu, mas não enviou resultados."
        )
        return

    player = result.get("data", {}).get("player", {})
    banker = result.get("data", {}).get("banker", {})

    message = (
        "✅ LIGAÇÃO COM A API CONFIRMADA\n\n"
        f"ID: {result.get('id')}\n"
        f"Mesa: {result.get('tableId')}\n"
        f"Resultado: {str(result.get('outcome')).upper()}\n\n"
        f"PLAYER: {player.get('score')}\n"
        f"BANKER: {banker.get('score')}\n\n"
        f"Data: {result.get('settledAt')}\n\n"
        "Agora precisamos comparar com a ElephantBet."
    )

    await update.message.reply_text(message)

except Exception as error:
    print("ERRO:", repr(error))
    await update.message.reply_text(
        "❌ Não foi possível consultar a API. "
        "Verifica a chave e tenta novamente."
    )

def main():
app = Application.builder().token(TOKEN).build()

app.add_handler(CommandHandler("start", start))
app.add_handler(CommandHandler("teste", teste))

print("ELEPHANTBET BAC BO IA PRO iniciado!")

app.run_polling()

if name == "main":
main()
